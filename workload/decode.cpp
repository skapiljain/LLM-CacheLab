#include "decode_marker.h"
#include "llama.h"

#include <algorithm>
#include <fstream>
#include <iostream>
#include <memory>
#include <stdexcept>
#include <string>
#include <vector>

int main(int argc, char **argv) try {
    if (argc != 6) {
        throw std::runtime_error("usage: cachelab-decode MODEL PROMPT CONTEXT GENERATE SEED");
    }
    const int context_tokens = std::stoi(argv[3]);
    const int generate = std::stoi(argv[4]);
    const auto seed = static_cast<uint32_t>(std::stoul(argv[5]));
    if (context_tokens < 1 || generate < 2 || context_tokens > 4096 - generate) {
        throw std::runtime_error("need at least one prompt token, two generated tokens and room in the 4096-token context");
    }

    std::ifstream prompt_file(argv[2]);
    const std::string paragraph((std::istreambuf_iterator<char>(prompt_file)), {});
    if (paragraph.empty()) {
        throw std::runtime_error("prompt is empty or unreadable");
    }
    // Tokenize the same expanded text for every depth, then take the exact token prefix.
    std::string history;
    for (int i = 0; i < 256; ++i) {
        history += paragraph;
    }

    llama_backend_init();
    auto model_options = llama_model_default_params();
    model_options.n_gpu_layers = 0;
    const std::unique_ptr<llama_model, decltype(&llama_model_free)> model(
        llama_model_load_from_file(argv[1], model_options), llama_model_free);
    if (!model) {
        throw std::runtime_error("GGUF model load failed");
    }
    const auto *vocab = llama_model_get_vocab(model.get());
    std::vector<llama_token> tokens(history.size() + 2);
    const int actual = llama_tokenize(vocab, history.data(), history.size(), tokens.data(), tokens.size(), true, false);
    if (actual < context_tokens) {
        throw std::runtime_error("expanded prompt did not tokenize to the requested depth");
    }
    tokens.resize(context_tokens);

    auto context_options = llama_context_default_params();
    context_options.n_ctx = 4096;
    context_options.n_batch = 512;
    context_options.n_ubatch = 512;
    context_options.n_threads = context_options.n_threads_batch = 1;
    context_options.offload_kqv = false;
    const std::unique_ptr<llama_context, decltype(&llama_free)> context(
        llama_init_from_model(model.get(), context_options), llama_free);
    if (!context) {
        throw std::runtime_error("llama context creation failed");
    }
    std::cout << "{\"event\":\"settings\",\"gpu_layers\":0,\"threads\":1,\"threads_batch\":1,"
                 "\"batch_size\":512,\"context_capacity\":4096,\"context_tokens\":"
              << tokens.size() << ",\"prompt_tokens\":[";
    for (size_t i = 0; i < tokens.size(); ++i) {
        std::cout << (i ? "," : "") << tokens[i];
    }
    std::cout << "]}" << std::endl;

    for (int start = 0; start < context_tokens; start += context_options.n_batch) {
        const int count = std::min<int>(context_options.n_batch, context_tokens - start);
        if (llama_decode(context.get(), llama_batch_get_one(tokens.data() + start, count)) != 0) {
            throw std::runtime_error("prompt evaluation failed");
        }
    }
    std::cout << "{\"event\":\"prefill_end\"}" << std::endl;
    const std::unique_ptr<llama_sampler, decltype(&llama_sampler_free)> sampler(
        llama_sampler_chain_init(llama_sampler_chain_default_params()), llama_sampler_free);
    llama_sampler_chain_add(sampler.get(), llama_sampler_init_top_k(40));
    llama_sampler_chain_add(sampler.get(), llama_sampler_init_dist(seed));

    llama_token token = 0;
    for (int index = 1; index <= generate; ++index) {
        if (index > 1) {
            std::cout << "{\"event\":\"decode_begin\",\"generated_index\":" << index << "}" << std::endl;
            cachelab_decode_begin();
            const int status = llama_decode(context.get(), llama_batch_get_one(&token, 1));
            cachelab_decode_end();
            if (status != 0) {
                throw std::runtime_error("single-token evaluation failed");
            }
            std::cout << "{\"event\":\"decode_end\",\"generated_index\":" << index << "}" << std::endl;
        }
        token = llama_sampler_sample(sampler.get(), context.get(), -1);
        if (llama_vocab_is_eog(vocab, token)) {
            throw std::runtime_error("model reached an end token before the requested generation length");
        }
        std::cout << "{\"event\":\"generated\",\"index\":" << index << ",\"token_id\":" << token << "}" << std::endl;
    }
    return 0;
} catch (const std::exception &error) {
    std::cerr << error.what() << '\n';
    return 1;
}
