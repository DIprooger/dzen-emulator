FROM mcr.microsoft.com/playwright/python:v1.48.0-jammy

ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

# 1) Xvfb + WM + Chrome
RUN apt-get update && apt-get install -y --no-install-recommends \
    xvfb \
    fluxbox \
    wget \
    gnupg \
    ca-certificates \
    && wget -qO- https://dl.google.com/linux/linux_signing_key.pub \
         | gpg --dearmor -o /usr/share/keyrings/google-linux-signing-keyring.gpg \
    && echo "deb [arch=amd64 signed-by=/usr/share/keyrings/google-linux-signing-keyring.gpg] http://dl.google.com/linux/chrome/deb/ stable main" \
         > /etc/apt/sources.list.d/google-chrome.list \
    && apt-get update && apt-get install -y --no-install-recommends \
         google-chrome-stable \
    && rm -rf /var/lib/apt/lists/*

# 2) Зависимости проекта
COPY requirements.txt .
RUN pip install --upgrade pip && pip install -r requirements.txt

# 3) Исходники
COPY . .

# 4) Скрипт запуска
RUN chmod +x /app/start.sh

# раз uvicorn теперь слушает 8021
EXPOSE 8021
CMD ["/app/start.sh"]

