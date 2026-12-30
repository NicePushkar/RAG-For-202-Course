# Use only the isolated northwind202 kind cluster.
$ErrorActionPreference = "Stop"
Set-Location (Split-Path -Parent $PSScriptRoot)
$env:KUBECONFIG = Join-Path $PWD "runtime/kubeconfig"
if ((kubectl config current-context) -ne "kind-northwind202") { throw "Unexpected context" }
$kind = Join-Path $PWD "runtime/kind.exe"
New-Item -ItemType Directory -Force evidence | Out-Null
docker image save --platform linux/amd64 -o runtime/northwind.tar northwind-api:local northwind-web:local
if ($LASTEXITCODE) { throw "Image export failed" }
& $kind load image-archive runtime/northwind.tar --name northwind202
if ($LASTEXITCODE) { throw "Image load failed" }
kubectl apply -f deployment/k8s.yaml
if ($LASTEXITCODE) { throw "Apply failed" }
# Pass credentials through stdin. Do not save a populated Secret in YAML.
.venv\Scripts\python -c "import json,os;from dotenv import load_dotenv;load_dotenv('.env');print(json.dumps(dict(apiVersion='v1',kind='Secret',metadata=dict(name='copilot'),stringData={k:os.environ[k] for k in ['JWT_SECRET','DEMO_PASSWORD','GEMINI_API_KEY']})))" | kubectl apply -f -
if ($LASTEXITCODE) { throw "Secret failed" }
kubectl rollout restart deployment/api
kubectl rollout status deployment/api --timeout=25m
if ($LASTEXITCODE) { throw "API readiness failed" }
kubectl get pods | Tee-Object evidence/ready.txt
try {
    kubectl scale deployment/qdrant --replicas=0
    kubectl wait --for=condition=Ready=false pod -l app=api --timeout=180s
    kubectl get pods | Tee-Object evidence/interrupted.txt
} finally {
    kubectl scale deployment/qdrant --replicas=1
    kubectl rollout status deployment/qdrant
    kubectl wait --for=condition=Ready pod -l app=api --timeout=180s
    kubectl get pods | Tee-Object evidence/restored.txt
}
