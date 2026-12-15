FROM python:3.12-slim

WORKDIR /app

# Use Tsinghua PyPI mirror by default for fast builds in mainland China
ARG PIP_INDEX_URL=https://pypi.tuna.tsinghua.edu.cn/simple
ENV TZ=Asia/Shanghai \
    PYTHONUNBUFFERED=1

COPY requirements.txt .
RUN pip install --no-cache-dir -i ${PIP_INDEX_URL} -r requirements.txt

COPY backend ./backend
COPY frontend ./frontend
COPY pyproject.toml ./

RUN mkdir -p /app/data/timetables /app/data/bell_schedules /app/data/invigilations

EXPOSE 8060

CMD ["uvicorn", "backend.main:app", "--host", "0.0.0.0", "--port", "8060"]
