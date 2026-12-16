#include "pin.H"
#include "trace_instruction.h"
#include "ggml.h"

#include <algorithm>
#include <atomic>
#include <fstream>
#include <iostream>
#include <map>
#include <unordered_map>
#include <vector>

namespace {
static_assert(sizeof(input_instr) == 64, "unexpected ChampSim record size");
KNOB<std::string> output(KNOB_MODE_WRITEONCE, "pintool", "o", "", "binary trace file");
KNOB<UINT64> limit(KNOB_MODE_WRITEONCE, "pintool", "t", "1000000", "instruction cap");
KNOB<UINT64> skip(KNOB_MODE_WRITEONCE, "pintool", "p15_skip", "0", "owner-thread instructions to skip after the selected begin marker");
KNOB<UINT32> decode_index(KNOB_MODE_WRITEONCE, "pintool", "p15_decode", "2", "generated-token index (first marked evaluation is 2)");
KNOB<std::string> profile_path(KNOB_MODE_WRITEONCE, "pintool", "p15_symbols", "", "write function and thread counts instead of a trace");
KNOB<UINT64> interval(KNOB_MODE_WRITEONCE, "pintool", "p15_interval", "100000", "profile bucket size in instructions per thread");
KNOB<std::string> region_path(KNOB_MODE_WRITEONCE, "pintool", "p15_regions", "", "dump selected runtime tensor address ranges");
std::ofstream recording;
std::ofstream profile;
std::atomic<bool> active{false};
std::atomic<THREADID> owner{INVALID_THREADID};
UINT32 generated_index = 1;
UINT64 seen = 0;
UINT64 written = 0;
bool ended = false;
input_instr current{};

struct ThreadProfile {
    UINT64 instructions = 0;
    UINT64 bucket = 0;
    UINT32 routine = 0;
    UINT64 pending = 0;
    std::map<std::pair<UINT64, UINT32>, UINT64> counts;

    void flush() {
        if (pending) {
            counts[{bucket, routine}] += pending;
            pending = 0;
        }
    }
};

TLS_KEY profile_key;
PIN_LOCK profile_lock;
std::map<THREADID, ThreadProfile *> threads;
std::unordered_map<std::string, UINT32> routine_ids;
std::vector<std::string> routines;
bool profiling = false;
UINT64 bucket_size = 0;
std::map<std::string, ADDRINT> tensors;

std::string region(const std::string &name) {
    if (name.compare(0, 9, "cache_k_l") == 0 || name.compare(0, 9, "cache_v_l") == 0) {
        return "kv";
    }
    const auto tail = name.find_last_of('.');
    if (tail != std::string::npos && (name.substr(tail) == ".weight" || name.substr(tail) == ".bias")) {
        return "weight";
    }
    return "";
}

void tensor_allocated(ADDRINT address) {
    if (owner != INVALID_THREADID) {
        return;
    }
    ggml_tensor tensor{};
    if (PIN_SafeCopy(&tensor, reinterpret_cast<const void *>(address), sizeof(tensor)) == sizeof(tensor)) {
        const std::string name(tensor.name, strnlen(tensor.name, sizeof(tensor.name)));
        if (!region(name).empty()) {
            tensors[name] = address;
        }
    }
}

void save_regions() {
    std::ofstream file(region_path.Value());
    file << "region\ttensor\tstart\tend\n";
    for (const auto &entry : tensors) {
        ggml_tensor tensor{};
        if (PIN_SafeCopy(&tensor, reinterpret_cast<const void *>(entry.second), sizeof(tensor)) != sizeof(tensor)
                || !tensor.data || entry.first != tensor.name
                || tensor.ne[1] <= 0 || tensor.ne[2] <= 0 || tensor.ne[3] <= 0) {
            continue;
        }
        // For contiguous ggml tensors nb[1] is the full packed row size even for block quantization.
        const auto row_bytes = tensor.nb[1];
        const auto slice_bytes = row_bytes * tensor.ne[1];
        const auto plane_bytes = slice_bytes * tensor.ne[2];
        if (tensor.nb[2] != slice_bytes || tensor.nb[3] != plane_bytes) {
            continue;
        }
        const auto start = reinterpret_cast<ADDRINT>(tensor.data);
        file << region(entry.first) << '\t' << entry.first << '\t' << start << '\t'
             << start + plane_bytes * tensor.ne[3] << '\n';
    }
}

void thread_start(THREADID thread, CONTEXT *, INT32, VOID *) {
    auto *data = new ThreadProfile;
    PIN_SetThreadData(profile_key, data, thread);
    PIN_GetLock(&profile_lock, thread + 1);
    threads.emplace(thread, data);
    PIN_ReleaseLock(&profile_lock);
}

UINT32 symbol_id(ADDRINT ip) {
    const auto routine = RTN_FindByAddress(ip);
    const auto image = IMG_FindByAddress(ip);
    std::string module = IMG_Valid(image) ? IMG_Name(image) : "[unmapped]";
    const auto slash = module.find_last_of('/');
    if (slash != std::string::npos) {
        module.erase(0, slash + 1);
    }
    const auto name = RTN_Valid(routine) ? RTN_Name(routine) : "[unresolved]";
    const std::string label = module + "\t" + name;
    auto entry = routine_ids.emplace(label, routines.size());
    if (entry.second) {
        routines.push_back(label);
    }
    return entry.first->second;
}

void profile_instruction(THREADID thread, UINT32 routine) {
    if (active) {
        auto &data = *static_cast<ThreadProfile *>(PIN_GetThreadData(profile_key, thread));
        const UINT64 bucket = data.instructions++ / bucket_size;
        if (bucket != data.bucket || routine != data.routine) {
            data.flush();
            data.bucket = bucket;
            data.routine = routine;
        }
        ++data.pending;
    }
}

void begin(THREADID thread) {
    if (++generated_index != decode_index.Value()) {
        return;
    }
    THREADID unclaimed = INVALID_THREADID;
    if (owner.compare_exchange_strong(unclaimed, thread)) {
        if (!region_path.Value().empty()) {
            save_regions();
        }
        active = true;
        // Re-instrument code already seen during prefill on its first decode execution.
        PIN_RemoveInstrumentation();
    }
}

void end(THREADID thread) {
    if (thread == owner && !ended) {
        ended = true;
        active = false;
        PIN_RemoveInstrumentation();
    }
}

void image_loaded(IMG image, VOID *) {
    if (!IMG_IsMainExecutable(image)) {
        return;
    }
    std::cerr << "cachelab_image main_bias=" << IMG_LoadOffset(image) << '\n';
    if (!region_path.Value().empty()) {
        RTN alloc = RTN_FindByName(image, "ggml_backend_tensor_alloc");
        if (RTN_Valid(alloc)) {
            RTN_Open(alloc);
            RTN_InsertCall(alloc, IPOINT_BEFORE, AFUNPTR(tensor_allocated), IARG_FUNCARG_ENTRYPOINT_VALUE, 1, IARG_END);
            RTN_Close(alloc);
        }
    }
    for (auto name : {"cachelab_decode_begin", "cachelab_decode_end"}) {
        RTN routine = RTN_FindByName(image, name);
        if (RTN_Valid(routine)) {
            RTN_Open(routine);
            const AFUNPTR callback = std::string(name) == "cachelab_decode_begin"
                ? AFUNPTR(begin) : AFUNPTR(end);
            RTN_InsertCall(routine, IPOINT_BEFORE, callback, IARG_THREAD_ID, IARG_END);
            RTN_Close(routine);
        }
    }
}

bool capturing(THREADID thread) {
    return active && thread == owner && seen > skip.Value();
}

void reset(THREADID thread, ADDRINT ip) {
    if (active && thread == owner && ++seen > skip.Value()) {
        current = {};
        current.ip = ip;
    }
}

void branch(THREADID thread, BOOL taken) {
    if (capturing(thread)) {
        current.is_branch = 1;
        current.branch_taken = taken;
    }
}

template <class T, size_t Size>
void append(T (&items)[Size], T value) {
    const auto slot = std::find_if(std::begin(items), std::end(items),
        [value](T item) { return !item || item == value; });
    if (slot != std::end(items)) {
        *slot = value;
    }
}

unsigned char register_id(REG reg) {
    // ChampSim uses these three IDs to classify branches and infer stack behavior.
    reg = REG_FullRegName(reg);
    switch (reg) {
    case REG_INVALID_: return 0;
    case REG_STACK_PTR: return champsim::REG_STACK_POINTER;
    case REG_GFLAGS: return champsim::REG_FLAGS;
    case REG_INST_PTR: return champsim::REG_INSTRUCTION_POINTER;
    default: break;
    }
    static std::map<REG, unsigned char> ids;
    const auto old = ids.find(reg);
    if (old != ids.end()) {
        return old->second;
    }
    const auto next = 32 + ids.size();
    if (next > 255) {
        std::cerr << "Too many distinct registers for ChampSim trace format\n";
        PIN_ExitProcess(1);
    }
    return ids.emplace(reg, next).first->second;
}

void reg_access(THREADID thread, UINT32 id, BOOL write) {
    if (!capturing(thread)) {
        return;
    }
    if (write) {
        append(current.destination_registers, static_cast<unsigned char>(id));
    } else {
        append(current.source_registers, static_cast<unsigned char>(id));
    }
}

void mem_access(THREADID thread, ADDRINT address, BOOL write) {
    if (!capturing(thread)) {
        return;
    }
    if (write) {
        append(current.destination_memory, static_cast<unsigned long long>(address));
    } else {
        append(current.source_memory, static_cast<unsigned long long>(address));
    }
}

void record(THREADID thread) {
    if (!capturing(thread)) {
        return;
    }
    recording.write(reinterpret_cast<const char *>(&current), sizeof(current));
    if (++written == limit.Value()) {
        active = false;
        PIN_RemoveInstrumentation();
    }
}

void instrument(INS instruction, VOID *) {
    if (!active) {
        return;
    }
    if (profiling) {
        INS_InsertCall(instruction, IPOINT_BEFORE, AFUNPTR(profile_instruction),
            IARG_THREAD_ID, IARG_UINT32, symbol_id(INS_Address(instruction)), IARG_END);
        return;
    }
    INS_InsertCall(instruction, IPOINT_BEFORE, AFUNPTR(reset),
        IARG_THREAD_ID, IARG_INST_PTR, IARG_END);
    if (INS_IsBranch(instruction)) {
        INS_InsertCall(instruction, IPOINT_BEFORE, AFUNPTR(branch),
            IARG_THREAD_ID, IARG_BRANCH_TAKEN, IARG_END);
    }
    for (UINT32 i = 0; i < INS_MaxNumRRegs(instruction); ++i) {
        INS_InsertCall(instruction, IPOINT_BEFORE, AFUNPTR(reg_access),
            IARG_THREAD_ID, IARG_UINT32, UINT32(register_id(INS_RegR(instruction, i))), IARG_BOOL, FALSE, IARG_END);
    }
    for (UINT32 i = 0; i < INS_MaxNumWRegs(instruction); ++i) {
        INS_InsertCall(instruction, IPOINT_BEFORE, AFUNPTR(reg_access),
            IARG_THREAD_ID, IARG_UINT32, UINT32(register_id(INS_RegW(instruction, i))), IARG_BOOL, TRUE, IARG_END);
    }
    for (UINT32 i = 0; i < INS_MemoryOperandCount(instruction); ++i) {
        if (INS_MemoryOperandIsRead(instruction, i)) {
            INS_InsertCall(instruction, IPOINT_BEFORE, AFUNPTR(mem_access),
                IARG_THREAD_ID, IARG_MEMORYOP_EA, i, IARG_BOOL, FALSE, IARG_END);
        }
        if (INS_MemoryOperandIsWritten(instruction, i)) {
            INS_InsertCall(instruction, IPOINT_BEFORE, AFUNPTR(mem_access),
                IARG_THREAD_ID, IARG_MEMORYOP_EA, i, IARG_BOOL, TRUE, IARG_END);
        }
    }
    INS_InsertCall(instruction, IPOINT_BEFORE, AFUNPTR(record), IARG_THREAD_ID, IARG_END);
}

void finish(INT32, VOID *) {
    if (profiling) {
        profile << "thread\tstart\tstop\timage\tfunction\tinstructions\n";
        for (const auto &entry : threads) {
            auto &data = *entry.second;
            data.flush();
            for (const auto &count : data.counts) {
                const auto start = count.first.first * bucket_size;
                profile << entry.first << '\t' << start << '\t'
                        << std::min(start + bucket_size, data.instructions) << '\t'
                        << routines.at(count.first.second) << '\t' << count.second << '\n';
            }
            delete entry.second;
        }
        profile.close();
        std::cerr << "cachelab_profile token=" << decode_index.Value() << " owner=" << owner.load()
                  << " marker_end=" << ended << " output_ok=" << bool(profile) << '\n';
        return;
    }
    recording.close();
    std::cerr << "cachelab_trace records=" << written << " marker_end=" << ended
              << " output_ok=" << bool(recording) << " token=" << decode_index.Value()
              << " owner=" << owner.load() << " skipped=" << std::min(seen, skip.Value()) << '\n';
}
}  // namespace

int main(int argc, char **argv) {
    PIN_InitSymbols();
    if (PIN_Init(argc, argv) || output.Value().empty() == profile_path.Value().empty()
            || !limit.Value() || !interval.Value() || decode_index.Value() < 2) {
        std::cerr << KNOB_BASE::StringKnobSummary() << '\n';
        return 1;
    }
    profiling = !profile_path.Value().empty();
    if (profiling) {
        profile.open(profile_path.Value());
        if (!profile) {
            return 1;
        }
        bucket_size = interval.Value();
        profile_key = PIN_CreateThreadDataKey(nullptr);
        PIN_InitLock(&profile_lock);
        PIN_AddThreadStartFunction(thread_start, nullptr);
    } else {
        recording.open(output.Value(), std::ios::binary);
        if (!recording) {
            return 1;
        }
    }
    IMG_AddInstrumentFunction(image_loaded, nullptr);
    INS_AddInstrumentFunction(instrument, nullptr);
    PIN_AddFiniFunction(finish, nullptr);
    PIN_StartProgram();
    return 1;
}
