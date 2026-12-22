web: python manage.py migrate && python manage.py load_initial_data && python manage.py collectstatic --noinput && gunicorn config.wsgi --bind 0.0.0.0:$PORT
