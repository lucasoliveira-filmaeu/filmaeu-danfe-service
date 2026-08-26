FROM python:3.12-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY main.py danfe_simplificado.py gerar_xls.py .

ENV PORT=8080
EXPOSE 8080

# O Cloud Run injeta a variável PORT automaticamente; o --bind abaixo lê ela.
CMD exec gunicorn --bind 0.0.0.0:$PORT --workers 2 --threads 4 --timeout 60 main:app