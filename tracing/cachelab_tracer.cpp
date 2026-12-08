#include "pin.H"
#include "trace_instruction.h"

#include <algorithm>
#include <atomic>
#include <fstream>
#include <iostream>
#include <map>

namespace {
static_assert(sizeof(input_instr) == 64, "unexpected ChampSim record size");
KNOB<std::string> output(KNOB_MODE_WRITEONCE, "pintool", "o", "", "binary trace file");
KNOB<UINT64> limit(KNOB_MODE_WRITEONCE, "pintool", "t", "1000000", "instruction cap");
std::ofstream recording;
std::atomic<bool> active{false};
std::atomic<THREADID> owner{INVALID_THREADID};
UINT64 written = 0;
bool ended = false;
input_instr current{};

void begin(THREADID thread) {
    THREADID unclaimed = INVALID_THREADID;
    if (owner.compare_exchange_strong(unclaimed, thread)) {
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
    return active && thread == owner;
}

void reset(THREADID thread, ADDRINT ip) {
    if (capturing(thread)) {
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
    recording.close();
    std::cerr << "cachelab_trace records=" << written << " marker_end=" << ended
              << " output_ok=" << bool(recording) << '\n';
}
}  // namespace

int main(int argc, char **argv) {
    PIN_InitSymbols();
    if (PIN_Init(argc, argv) || output.Value().empty() || !limit.Value()) {
        std::cerr << KNOB_BASE::StringKnobSummary() << '\n';
        return 1;
    }
    recording.open(output.Value(), std::ios::binary);
    if (!recording) {
        return 1;
    }
    IMG_AddInstrumentFunction(image_loaded, nullptr);
    INS_AddInstrumentFunction(instrument, nullptr);
    PIN_AddFiniFunction(finish, nullptr);
    PIN_StartProgram();
    return 1;
}
