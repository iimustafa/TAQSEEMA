from django.urls import path

from . import views, views_academy, views_media

app_name = "professionals"

urlpatterns = [
    path("", views.discover, name="discover"),
    path("me/", views.dashboard, name="dashboard"),
    path("me/badges/", views.my_badges, name="badges"),
    path("me/requests/", views.requests_list, name="requests"),
    path("me/portfolio/", views.portfolio, name="portfolio"),
    path("me/portfolio/albums/<int:pk>/", views.album_edit, name="album_edit"),
    path("me/portfolio/photos/<int:pk>/", views.item_edit, name="item_edit"),
    path("me/portfolio/photos/<int:pk>/<str:action>/", views.item_action, name="item_action"),
    path("me/<str:kind>/", views.edit, name="edit"),
    path("me/<str:kind>/work/", views.add_work, name="add_work"),
    path("me/<str:kind>/work/<int:pk>/delete/", views.delete_work, name="delete_work"),
    path("me/<str:kind>/qualifications/", views.add_qualification, name="add_qualification"),
    path("requests/<int:pk>/", views.request_detail, name="request"),
    path("requests/<int:pk>/move/", views.request_move, name="request_move"),
    path("requests/<int:pk>/review/", views.review, name="review"),
    path("reviews/<int:pk>/report/", views.report_review, name="report_review"),
    # Commentator academy
    path("academy/commentary/", views_academy.commentary_home, name="commentary"),
    path("academy/commentary/<int:pk>/", views_academy.commentary_test, name="commentary_test"),
    path("recordings/", views_academy.recordings, name="recordings"),
    path("recordings/upload/", views_academy.upload_recording, name="upload_recording"),
    path("recordings/<int:pk>/", views_academy.recording_detail, name="recording"),
    path("recordings/<int:pk>/status/", views_academy.recording_status, name="recording_status"),
    path("recordings/<int:pk>/<str:action>/", views_academy.recording_action, name="recording_action"),
    # Referee academy
    path("academy/referee/", views_academy.referee_home, name="referee"),
    path("academy/referee/license/", views_academy.license_status, name="license"),
    path("certificates/<str:number>/", views_academy.certificate, name="certificate"),
    path("academy/referee/<int:pk>/start/", views_academy.referee_start, name="referee_start"),
    path("academy/referee/attempts/<int:pk>/", views_academy.attempt, name="attempt"),
    path("academy/referee/attempts/<int:pk>/<str:action>/", views_academy.attempt_action, name="attempt_action"),
    # Private media
    path("media/photos/<int:pk>/<str:size>/", views_media.photo, name="photo"),
    path("media/recordings/<int:pk>/", views_media.recording, name="audio"),
    path("media/commentary-videos/<int:pk>/", views_media.commentary_video, name="commentary_video"),
    path("media/question-videos/<int:pk>/", views_media.question_video, name="question_video"),
    path("media/qualifications/<int:pk>/", views_media.qualification_document, name="qualification_document"),
    # Public pages (last: they match any kind/username)
    path("<str:kind>/<str:username>/", views.profile, name="profile"),
    path("<str:kind>/<str:username>/hire/", views.hire, name="hire"),
    path("<str:kind>/<str:username>/albums/<int:pk>/", views.album, name="album"),
]
