web: python manage.py migrate && python manage.py loaddata initial_data.json && python manage.py collectstatic --noinput && gunicorn config.wsgi --bind 0.0.0.0:$PORT
