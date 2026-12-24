#!/bin/sh
set -e
export DEBUG="${DEBUG:-0}"
python manage.py makemigrations shop --noinput
python manage.py migrate --noinput
python manage.py collectstatic --noinput
python manage.py setup_roles
python manage.py seed_locations
python manage.py seed_search_words
python manage.py purge_trash || true
python manage.py backup_data || true
python manage.py site_check || true
if [ -n "$DJANGO_SUPERUSER_PASSWORD" ]; then
  python manage.py createsuperuser --noinput || echo "Admin already exists"
fi
exec gunicorn config.wsgi --bind "0.0.0.0:${PORT:-8000}"
