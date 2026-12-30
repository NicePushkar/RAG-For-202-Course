FROM python:3.12-slim
RUN useradd -m -u 10001 app
WORKDIR /srv
COPY requirements.txt .
RUN pip install --no-cache-dir torch==2.7.1 --index-url https://download.pytorch.org/whl/cpu && pip install --no-cache-dir -r requirements.txt
RUN mkdir /state && chown app /state
ENV DB=/state/service.db
USER app
RUN python -c "from sentence_transformers import SentenceTransformer; SentenceTransformer('BAAI/bge-base-en-v1.5')"
ENV HF_HUB_OFFLINE=1
COPY data data
COPY backend/ backend/
COPY frontend/ frontend/
CMD ["uvicorn","backend.api:app","--host","0.0.0.0","--port","8000","--no-access-log"]
