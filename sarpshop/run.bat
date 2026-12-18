@echo off
cd /d %~dp0
if not exist venv python -m venv venv
call venv\Scripts\activate
pip install -r requirements.txt || goto end
python manage.py makemigrations shop || goto end
python manage.py migrate || goto end
python manage.py setup_roles || goto end
python manage.py seed_locations || goto end
python manage.py test shop || goto end
echo Admin account: python manage.py createsuperuser
python manage.py runserver
:end
pause
