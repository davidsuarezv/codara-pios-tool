# Start from a small official Python image
FROM python:3.12-slim

# All commands below run inside /app in the container
WORKDIR /app

# Install dependencies first, so Docker can cache this step
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy the rest of the code
COPY . .

# Document which port the app uses
EXPOSE 8501

# Run Streamlit: fixed port, reachable from outside the container, no browser
CMD ["streamlit", "run", "app.py", "--server.port=8501", "--server.address=0.0.0.0", "--server.headless=true"]