FROM python:3.12-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY ai-service/requirements.txt .
RUN pip install --no-cache-dir --index-url https://download.pytorch.org/whl/cpu 'torch>=2.9,<3' && pip install --no-cache-dir -r requirements.txt
COPY ai-service/app ./app
COPY ai-service/data ./data
COPY ml/__init__.py ml/models.py ml/features.py ml/artifacts.py ml/rank_features.py ml/asr.py ml/text_emotion.py ml/review_network.py ml/review_fragments.py ./ml/
RUN useradd --create-home app
USER app
EXPOSE 8000
CMD ["python", "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
