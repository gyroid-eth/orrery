### 日本語の音声認識の既定を全環境で Kanaria に変更

Apple Silicon（MLX）・NVIDIA GPU（CUDA）・CPU-Light のすべてで、既定（`Auto`）のまま認識言語を **JA** にしたとき Kanaria（q8・`sherpa-onnx`、CPU）を使うようにしました。**EN** と **Auto** は各プロファイルの Whisper のままです。初回 **JA** 時の任意導入（約 350 MB、`Skip & use Whisper` で辞退可）も全環境で同じ流れになり、Settings で `Whisper` に戻すこともできます。
