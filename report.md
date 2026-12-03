# LLM Benchmark Log & CSV Analysis

## Run Summary
- **Default Jinja**: 57 models (53 complete, 0 partial, 4 failed), 1824 rows
- **Custom Jinja**: 57 models (52 complete, 1 partial, 4 failed), 1824 rows

## Overall Speed Comparison (Paired Complete Models, n=52)
| Metric | Default Jinja | Custom Jinja | Speedup / Ratio |
|---|---:|---:|---:|
| TTFT Mean | 0.0789s | 0.0429s | 1.84x |
| TTFT Median | 0.0380s | 0.0280s | 1.36x |
| T/s Mean | 221.20 | 222.30 | 1.00x |
| T/s Median | 153.39 | 155.00 | 1.01x |
| Format OK | 95.0% | 95.6% | - |

## Failed & Partial Models
- **K2 Horizon MoVA 36B A4B** (Custom Jinja, PARTIAL (30/32 ok)): `Timeout!: Ran out of time (67 s)`
- **Raon 1 nano** (Default Jinja, FAILED): `unknown model architecture: 'raon1nano'`
- **Raon 1 nano** (Custom Jinja, FAILED): `unknown model architecture: 'raon1nano'`
- **Raon 1 mini preview** (Default Jinja, FAILED): `unknown model architecture: 'raon1'`
- **Raon 1 mini preview** (Custom Jinja, FAILED): `unknown model architecture: 'raon1'`
- **GigaChat4 37B A4B** (Default Jinja, FAILED): `unknown model architecture: 'gigachat4'`
- **GigaChat4 37B A4B** (Custom Jinja, FAILED): `unknown model architecture: 'gigachat4'`
- **SenseNova Loop 9B** (Default Jinja, FAILED): `unknown model architecture: 'sensenova_loop'`
- **SenseNova Loop 9B** (Custom Jinja, FAILED): `unknown model architecture: 'sensenova_loop'`

## Per-Model Comparison (53 models)
| Model | N (D/C) | TTFT Default Jinja | TTFT Custom Jinja | TTFT Speedup | T/s Default Jinja | T/s Custom Jinja | T/s Ratio | Format OK (D/C) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| LFM2.5 2.6B | 32/32 | 0.114s | 0.017s | 6.68x | 261.3 | 261.2 | 1.00x | 100.0% / 96.9% |
| Qwen3.6 35B A3B | 32/32 | 0.888s | 0.137s | 6.46x | 39.4 | 41.3 | 1.05x | 100.0% / 100.0% |
| Qwen3.5 9B | 32/32 | 0.219s | 0.037s | 5.95x | 91.7 | 93.1 | 1.01x | 100.0% / 100.0% |
| Qwen3.5 4B | 32/32 | 0.150s | 0.026s | 5.82x | 145.8 | 148.7 | 1.02x | 100.0% / 100.0% |
| Ternary-Bonsai-2-9B | 32/32 | 0.197s | 0.034s | 5.76x | 134.6 | 135.3 | 1.01x | 100.0% / 100.0% |
| Ternary-Bonsai-2-4B | 32/32 | 0.138s | 0.026s | 5.36x | 187.6 | 196.1 | 1.05x | 100.0% / 96.9% |
| LFM2.5 24B A2B | 32/32 | 0.199s | 0.041s | 4.89x | 245.2 | 243.5 | 0.99x | 100.0% / 78.1% |
| Ternary-Bonsai-2-2B | 32/32 | 0.096s | 0.020s | 4.71x | 250.4 | 253.1 | 1.01x | 100.0% / 100.0% |
| Qwen3.5 2B | 32/32 | 0.070s | 0.017s | 4.23x | 260.7 | 264.2 | 1.01x | 100.0% / 100.0% |
| Qwen3.6 14B A3B VibeForged | 32/32 | 0.151s | 0.042s | 3.61x | 146.6 | 154.3 | 1.05x | 100.0% / 100.0% |
| Qwen3.5 0.8B | 32/32 | 0.057s | 0.016s | 3.61x | 323.5 | 338.1 | 1.04x | 100.0% / 100.0% |
| LFM3 1.7B | 32/32 | 0.017s | 0.013s | 1.32x | 304.6 | 319.5 | 1.05x | 93.8% / 75.0% |
| gemma 4 26B A4B | 32/32 | 0.120s | 0.093s | 1.29x | 51.4 | 54.2 | 1.05x | 100.0% / 100.0% |
| MiniCPM5 1B | 32/32 | 0.017s | 0.014s | 1.27x | 336.8 | 408.4 | 1.21x | 100.0% / 100.0% |
| Lythri 4B A2B | 32/32 | 0.021s | 0.017s | 1.26x | 194.8 | 195.4 | 1.00x | 100.0% / 100.0% |
| Lythri 7B A4B | 32/32 | 0.033s | 0.027s | 1.22x | 110.6 | 112.8 | 1.02x | 100.0% / 50.0% |
| MiniCPM5 2B | 32/32 | 0.026s | 0.022s | 1.22x | 196.0 | 236.3 | 1.21x | 100.0% / 100.0% |
| NVIDIA Nemotron 3 Nano 4B | 32/32 | 0.028s | 0.024s | 1.19x | 150.1 | 156.2 | 1.04x | 100.0% / 100.0% |
| Ling 3.0 tiny | 32/32 | 0.032s | 0.028s | 1.14x | 220.9 | 232.7 | 1.05x | 100.0% / 100.0% |
| Spark-X2.6 1.7B | 32/32 | 0.024s | 0.021s | 1.14x | 232.7 | 247.8 | 1.06x | 100.0% / 100.0% |
| maple preview | 32/32 | 0.035s | 0.031s | 1.13x | 434.8 | 331.2 | 0.76x | 50.0% / 75.0% |
| Llama-3.2-1B | 32/32 | 0.013s | 0.011s | 1.12x | 418.0 | 448.0 | 1.07x | 100.0% / 100.0% |
| LFM2.5 230M | 32/32 | 0.007s | 0.006s | 1.12x | 893.5 | 864.5 | 0.97x | 100.0% / 100.0% |
| gemma 4 12B | 32/32 | 0.063s | 0.057s | 1.11x | 62.6 | 63.9 | 1.02x | 100.0% / 53.1% |
| LFM2.5 1.2B | 32/32 | 0.013s | 0.012s | 1.11x | 457.1 | 476.9 | 1.04x | 100.0% / 100.0% |
| granite 4.2 3B | 32/32 | 0.030s | 0.027s | 1.11x | 156.0 | 176.0 | 1.13x | 100.0% / 100.0% |
| Ternary-Bonsai-2-27B | 32/32 | 0.096s | 0.087s | 1.10x | 47.9 | 54.7 | 1.14x | 100.0% / 100.0% |
| gemma-4-E2B | 32/32 | 0.018s | 0.017s | 1.10x | 177.0 | 183.4 | 1.04x | 100.0% / 100.0% |
| LFM2.5 350M | 32/32 | 0.008s | 0.008s | 1.08x | 690.6 | 685.9 | 0.99x | 100.0% / 100.0% |
| NVIDIA Nemotron 3.5 Lightning 30B A3B | 32/32 | 0.200s | 0.187s | 1.07x | 42.2 | 44.3 | 1.05x | 100.0% / 100.0% |
| Llama-3.2-3B | 32/32 | 0.022s | 0.021s | 1.06x | 199.7 | 211.0 | 1.06x | 100.0% / 100.0% |
| Hy Memory 30B A3B | 32/32 | 0.138s | 0.130s | 1.06x | 73.3 | 72.5 | 0.99x | 100.0% / 100.0% |
| LFM2.5 8B A1B | 32/32 | 0.023s | 0.022s | 1.06x | 353.3 | 341.4 | 0.97x | 0.0% / 100.0% |
| MiniCPM V 4.7 1B | 32/32 | 0.016s | 0.015s | 1.05x | 305.8 | 314.3 | 1.03x | 100.0% / 100.0% |
| MiMo V2.6 Distill Qwen 9B | 32/32 | 0.040s | 0.039s | 1.05x | 89.4 | 88.7 | 0.99x | 100.0% / 100.0% |
| NVIDIA Nemotron 3.5 Bolt E4B | 32/32 | 0.028s | 0.027s | 1.04x | 110.8 | 109.4 | 0.99x | 100.0% / 100.0% |
| gemma 4 E4B | 32/32 | 0.028s | 0.027s | 1.04x | 120.5 | 115.6 | 0.96x | 100.0% / 100.0% |
| Ministral 3 8B | 32/32 | 0.040s | 0.039s | 1.03x | 87.4 | 88.2 | 1.01x | 100.0% / 100.0% |
| Spark X2.6 4B | 32/32 | 0.028s | 0.027s | 1.02x | 147.0 | 144.0 | 0.98x | 100.0% / 100.0% |
| granite 4.2 8B | 32/32 | 0.043s | 0.043s | 1.01x | 92.9 | 94.8 | 1.02x | 100.0% / 100.0% |
| Ministral 3 14B | 32/32 | 0.055s | 0.054s | 1.01x | 58.7 | 60.2 | 1.03x | 100.0% / 100.0% |
| K2 Horizon 3.7B | 32/32 | 0.031s | 0.030s | 1.01x | 152.8 | 157.9 | 1.03x | 96.9% / 100.0% |
| Nanbeige Nanbeige4.2 3B | 32/32 | 0.045s | 0.045s | 1.01x | 105.3 | 105.7 | 1.00x | 100.0% / 62.5% |
| GLM 4.7 Flash REAP 23B A3B | 32/32 | 0.055s | 0.056s | 1.00x | 124.5 | 132.5 | 1.06x | 100.0% / 84.4% |
| Llama-3.1-8B | 32/32 | 0.036s | 0.037s | 0.99x | 103.8 | 105.3 | 1.01x | 100.0% / 100.0% |
| K2 Horizon MoVA 36B A4B | 32/30 | 0.257s | 0.264s | 0.98x | 33.6 | 34.1 | 1.01x | 100.0% / 100.0% |
| Ministral 3 3B | 32/32 | 0.034s | 0.035s | 0.96x | 150.5 | 148.7 | 0.99x | 100.0% / 100.0% |
| Supra-Router-51M | 32/32 | 0.005s | 0.006s | 0.93x | 1227.6 | 1225.7 | 1.00x | 100.0% / 100.0% |
| gpt oss 20b | 32/32 | 0.047s | 0.053s | 0.89x | 183.7 | 140.5 | 0.76x | 0.0% / 100.0% |
| Ternary Bonsai 2.5 27B | 32/32 | 0.099s | 0.112s | 0.88x | 50.3 | 53.8 | 1.07x | 100.0% / 100.0% |
| K2 Horizon 0.9B | 32/32 | 0.017s | 0.021s | 0.84x | 367.2 | 318.4 | 0.87x | 100.0% / 100.0% |
| MiniCPM V 4.7 35B A3B | 32/32 | 0.099s | 0.132s | 0.75x | 67.0 | 50.2 | 0.75x | 100.0% / 100.0% |
| GLM 4.7 Flash | 32/32 | 0.090s | 0.149s | 0.60x | 66.3 | 60.0 | 0.90x | 100.0% / 100.0% |

## Warnings & Anomalies
- Partial KV removal warnings: Default Jinja=403 vs Custom Jinja=26
- Prefix-match hits: Default Jinja=1346 vs Custom Jinja=1722
- **Ternary-Bonsai-2-2B** (Default Jinja): partial KV removal unsupported (33x full prompt re-eval)
- **Ternary-Bonsai-2-2B** (Custom Jinja): partial KV removal unsupported (1x full prompt re-eval)
- **Ternary-Bonsai-2-4B** (Default Jinja): partial KV removal unsupported (33x full prompt re-eval)
- **Ternary-Bonsai-2-4B** (Custom Jinja): partial KV removal unsupported (1x full prompt re-eval)
- **Ternary-Bonsai-2-9B** (Default Jinja): partial KV removal unsupported (33x full prompt re-eval)
- **Ternary-Bonsai-2-9B** (Custom Jinja): partial KV removal unsupported (1x full prompt re-eval)
- **Ternary-Bonsai-2-27B** (Default Jinja): partial KV removal unsupported (3x full prompt re-eval)
- **Ternary-Bonsai-2-27B** (Custom Jinja): partial KV removal unsupported (1x full prompt re-eval)
- **gemma 4 12B** (Custom Jinja): FORMAT OK=0 on 15/32 queries
- **Qwen3.5 0.8B** (Default Jinja): partial KV removal unsupported (33x full prompt re-eval)
- **Qwen3.5 0.8B** (Custom Jinja): partial KV removal unsupported (1x full prompt re-eval)
- **Qwen3.5 2B** (Default Jinja): partial KV removal unsupported (33x full prompt re-eval)
- **Qwen3.5 2B** (Custom Jinja): partial KV removal unsupported (1x full prompt re-eval)
- **Qwen3.5 4B** (Default Jinja): partial KV removal unsupported (33x full prompt re-eval)
- **Qwen3.5 4B** (Custom Jinja): partial KV removal unsupported (1x full prompt re-eval)
- **Qwen3.5 9B** (Default Jinja): partial KV removal unsupported (33x full prompt re-eval)
- **Qwen3.5 9B** (Custom Jinja): partial KV removal unsupported (1x full prompt re-eval)
- **Qwen3.6 14B A3B VibeForged** (Default Jinja): partial KV removal unsupported (33x full prompt re-eval)
- **Qwen3.6 14B A3B VibeForged** (Custom Jinja): partial KV removal unsupported (2x full prompt re-eval)
- **Qwen3.6 35B A3B** (Default Jinja): TTFT>=1.0s spike on 9 queries; partial KV removal unsupported (33x full prompt re-eval)
- **Qwen3.6 35B A3B** (Custom Jinja): partial KV removal unsupported (1x full prompt re-eval)
- **gpt oss 20b** (Default Jinja): FORMAT OK=0 on 32/32 queries
- **LFM2.5 1.2B** (Default Jinja): partial KV removal unsupported (3x full prompt re-eval)
- **LFM2.5 1.2B** (Custom Jinja): partial KV removal unsupported (1x full prompt re-eval)
- **GLM 4.7 Flash REAP 23B A3B** (Custom Jinja): FORMAT OK=0 on 5/32 queries
- **LFM2.5 2.6B** (Default Jinja): partial KV removal unsupported (33x full prompt re-eval)
- **LFM2.5 2.6B** (Custom Jinja): partial KV removal unsupported (1x full prompt re-eval)
- **LFM2.5 8B A1B** (Default Jinja): FORMAT OK=0 on 32/32 queries; partial KV removal unsupported (3x full prompt re-eval)
- **LFM2.5 8B A1B** (Custom Jinja): partial KV removal unsupported (1x full prompt re-eval)
- **LFM2.5 230M** (Default Jinja): partial KV removal unsupported (3x full prompt re-eval)
- **LFM2.5 230M** (Custom Jinja): partial KV removal unsupported (1x full prompt re-eval)
- **LFM2.5 350M** (Default Jinja): partial KV removal unsupported (3x full prompt re-eval)
- **LFM2.5 350M** (Custom Jinja): partial KV removal unsupported (1x full prompt re-eval)
- **LFM2.5 24B A2B** (Default Jinja): partial KV removal unsupported (33x full prompt re-eval)
- **LFM2.5 24B A2B** (Custom Jinja): FORMAT OK=0 on 7/32 queries; partial KV removal unsupported (1x full prompt re-eval)
- **LFM3 1.7B** (Default Jinja): USER TOKENS<=0 on 1 queries (KV accounting mismatch); partial KV removal unsupported (4x full prompt re-eval)
- **LFM3 1.7B** (Custom Jinja): FORMAT OK=0 on 8/32 queries; partial KV removal unsupported (1x full prompt re-eval)
- **NVIDIA Nemotron 3 Nano 4B** (Default Jinja): partial KV removal unsupported (3x full prompt re-eval)
- **NVIDIA Nemotron 3 Nano 4B** (Custom Jinja): partial KV removal unsupported (1x full prompt re-eval)
- **Ling 3.0 tiny** (Default Jinja): partial KV removal unsupported (3x full prompt re-eval)
- **Ling 3.0 tiny** (Custom Jinja): partial KV removal unsupported (1x full prompt re-eval)
- **maple preview** (Default Jinja): FORMAT OK=0 on 16/32 queries
- **maple preview** (Custom Jinja): FORMAT OK=0 on 8/32 queries; single-token response (NPC TOKENS<=1, T/s=0) on 8 queries
- **MiniCPM V 4.7 1B** (Default Jinja): partial KV removal unsupported (3x full prompt re-eval)
- **MiniCPM V 4.7 1B** (Custom Jinja): partial KV removal unsupported (1x full prompt re-eval)
- **MiniCPM V 4.7 35B A3B** (Default Jinja): partial KV removal unsupported (3x full prompt re-eval)
- **MiniCPM V 4.7 35B A3B** (Custom Jinja): partial KV removal unsupported (1x full prompt re-eval)
- **Nanbeige Nanbeige4.2 3B** (Custom Jinja): FORMAT OK=0 on 12/32 queries
- **MiMo V2.6 Distill Qwen 9B** (Default Jinja): partial KV removal unsupported (3x full prompt re-eval)
- **MiMo V2.6 Distill Qwen 9B** (Custom Jinja): partial KV removal unsupported (1x full prompt re-eval)
- **Lythri 7B A4B** (Custom Jinja): FORMAT OK=0 on 16/32 queries
- **Ternary Bonsai 2.5 27B** (Default Jinja): partial KV removal unsupported (3x full prompt re-eval)
- **Ternary Bonsai 2.5 27B** (Custom Jinja): partial KV removal unsupported (2x full prompt re-eval)
- **NVIDIA Nemotron 3.5 Lightning 30B A3B** (Default Jinja): partial KV removal unsupported (3x full prompt re-eval)
- **NVIDIA Nemotron 3.5 Lightning 30B A3B** (Custom Jinja): partial KV removal unsupported (1x full prompt re-eval)
