"""Export the project's merged Qwen2.5 checkpoint for llama.cpp. Requires gguf 0.19, numpy and safetensors."""
import json
from pathlib import Path
import gguf
import numpy as np
from safetensors import safe_open


def convert(src: Path, dst: Path):
    config=json.loads((src/'config.json').read_bytes())
    tok=json.loads((src/'tokenizer.json').read_bytes())
    assert config["model_type"]=="qwen2" and config["tie_word_embeddings"]
    assert tok["model"]["type"]=="BPE"
    tmp=dst.with_suffix('.part')
    if dst.exists() or tmp.exists():
        raise FileExistsError("Export to an unused filename, then verify before installing")
    w=gguf.GGUFWriter(tmp,"qwen2")
    w.add_name("Qwen2.5 0.5B Instruct - SignLink SFT")
    w.add_file_type(gguf.LlamaFileType.MOSTLY_Q8_0)
    w.add_quantization_version(gguf.GGML_QUANT_VERSION)
    w.add_block_count(config["num_hidden_layers"])
    w.add_context_length(config["max_position_embeddings"])
    w.add_embedding_length(config["hidden_size"])
    w.add_feed_forward_length(config["intermediate_size"])
    w.add_head_count(config["num_attention_heads"])
    w.add_head_count_kv(config["num_key_value_heads"])
    w.add_layer_norm_rms_eps(config["rms_norm_eps"])
    w.add_rope_freq_base(config["rope_parameters"]["rope_theta"])
    w.add_tokenizer_model('gpt2')
    w.add_tokenizer_pre('qwen2')
    n=config["vocab_size"]
    kind=gguf.TokenType
    names=[f'[PAD{i}]' for i in range(n)]
    types=[kind.UNUSED]*n
    for token,i in tok['model']['vocab'].items():
        names[i],types[i]=token,kind.NORMAL
    for item in tok['added_tokens']:
        i=item['id']
        names[i]=item['content']
        types[i]=kind.CONTROL if item['special'] else kind.USER_DEFINED
    assert names[151644:151646]==['<|im_start|>','<|im_end|>']
    w.add_token_list(names)
    w.add_token_types(types)
    w.add_token_merges([" ".join(pair) if isinstance(pair, list) else pair for pair in tok["model"]["merges"]])
    w.add_bos_token_id(config["bos_token_id"])
    w.add_eos_token_id(config["eos_token_id"])
    w.add_pad_token_id(151643)
    w.add_add_bos_token(False)
    w.add_add_eos_token(False)
    mapping=gguf.get_tensor_name_map(gguf.MODEL_ARCH.QWEN2,config["num_hidden_layers"])
    with safe_open(str(src/'model.safetensors'),framework='numpy') as weights:
        assert len(weights.keys())==290
        for key in weights.keys():
            name=mapping.get_name(key,try_suffixes=(".weight",".bias"))
            if not name:raise ValueError(key)
            x=weights.get_tensor(key)
            if x.ndim==2:
                q=gguf.GGMLQuantizationType.Q8_0
                packed=np.concatenate([gguf.quants.quantize(chunk,q) for chunk in np.array_split(x,max(1,len(x)//2048))])
                w.add_tensor(name,packed,raw_dtype=q)
            else:w.add_tensor(name,x.astype(np.float32))
    w.write_header_to_file()
    w.write_kv_data_to_file()
    w.write_tensors_to_file()
    w.close()
    tmp.replace(dst)
    print(dst,dst.stat().st_size)


if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser()
    p.add_argument('source',type=Path)
    p.add_argument('destination',type=Path)
    args=p.parse_args()
    convert(args.source,args.destination)
