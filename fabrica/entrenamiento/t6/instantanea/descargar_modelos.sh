set -e
cd /home/user/AXIOM-
export HF_HOME=/home/user/AXIOM-/local/hf_cache
export HF_HUB_DISABLE_XET=1
local/venv/bin/python -c "
from huggingface_hub import snapshot_download
p=snapshot_download('google/siglip2-base-patch16-224', revision='75de2d55ec2d0b4efc50b3e9ad70dba96a7b2fa2')
print('siglip2', p)
"
for i in 0 1; do curl -s -f -o local/t6/modelos/siglip2-b16-vision-q4.onnx.part$i https://axiom.alvarodesigns34.workers.dev/models/siglip2-b16-vision-q4.onnx.part$i; done
cat local/t6/modelos/siglip2-b16-vision-q4.onnx.part0 local/t6/modelos/siglip2-b16-vision-q4.onnx.part1 > local/t6/modelos/siglip2-b16-vision-q4.onnx
sha256sum local/t6/modelos/siglip2-b16-vision-q4.onnx
echo FIN
