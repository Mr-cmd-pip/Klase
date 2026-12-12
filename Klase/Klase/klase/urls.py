"""klase URL Configuration

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/4.0/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""

from django.contrib import admin
from django.urls import path, include
from django.conf import settings
from django.conf.urls.static import static
from django.templatetags.static import static as static_url
from django.views.generic import RedirectView
from main import views, error_pages
from froala_editor import views as froala_views


admin.site.site_header = "klase Administration"
admin.site.site_title = "klase Administration Portal"
admin.site.index_title = "Welcome to klase Administration Portal"


urlpatterns = [
    path('favicon.ico', RedirectView.as_view(url=static_url('images/figma/logo.svg'), permanent=True)),  # browsers ask for this on pages without an icon link
    path('admin/', admin.site.urls, name='admin'),
    path('student/', views.guestStudent, name='guestStudent'),
    path('teacher/', views.guestInstructor, name='guestInstructor'),
    path('', include('main.urls')),
    path('', include('discussion.urls')),
    path('', include('quizzes.urls')),
    path('', include('gradebook.urls')),
    path('', include('planner.urls')),
    path('', include('flashcards.urls')),
    path('', include('studygroups.urls')),
    path('', include('messaging.urls')),
    path('', include('siteadmin.urls')),
    path('', include('support.urls')),
    path('froala_editor/', include('froala_editor.urls')),
] + static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)

handler400 = 'main.error_pages.bad_request'
handler403 = 'main.error_pages.permission_denied'
handler404 = 'main.error_pages.page_not_found'
handler500 = 'main.error_pages.server_error'

if settings.DEBUG:
    urlpatterns += [path('dev/errors/<str:key>/', error_pages.preview)]
