# The recipe for the CleanLines image. "docker compose up --build" follows it from top to bottom.
#
# An image is a frozen copy of everything the app needs: Linux, Python, the packages and our
# code. A container is one running copy of an image. Containers are thrown away and replaced on
# every update, so nothing worth keeping may live inside one (see compose.yaml for the data).

# Start from a small Linux that already has Python.
FROM python:3.14-slim

WORKDIR /app

# Print log lines at once instead of holding them back.
ENV PYTHONUNBUFFERED=1

# Docker remembers the result of each step and repeats only from the first one that changed.
# Installing packages before copying the code means that a code change does not reinstall them.
COPY requirements.txt .
# Gunicorn is the web server. Flask's own is only meant for development.
RUN pip install --no-cache-dir -r requirements.txt gunicorn

COPY . .

# Do not run as root: if somebody breaks into the app, they get a user who can do very little.
# That user owns only the data folder.
RUN useradd --create-home cleanlines && mkdir -p instance && chown cleanlines instance
USER cleanlines

# The port inside the container. compose.yaml decides where it appears outside.
EXPOSE 8000

# What runs when a container starts: bring the database up to date, then serve the app.
# "exec" lets Gunicorn receive Docker's stop signal, so it can finish the requests it is handling.
# One worker process with several threads suits SQLite, which allows one writer at a time.
CMD ["sh", "-c", "alembic upgrade head && exec gunicorn --bind 0.0.0.0:8000 --workers 1 --threads 8 --timeout 60 --worker-tmp-dir /dev/shm --access-logfile - 'cleanlines.app:create_app()'"]
