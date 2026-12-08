
from django.contrib import admin
from django.urls import path, include
from myanime import views
from django.contrib.auth import views as auth_views
from django.conf.urls.static import static
from django.conf import settings
from django.views.generic import TemplateView
from myanime.forms import TelegramPasswordResetForm

urlpatterns = [
    path("admin/log-viewer/", include("log_viewer.urls")),
    path("admin/", admin.site.urls),
    path("api/v1/", include('myanime.api_urls')),
    # path('connect-telegram/', views.start_telegram_auth, name='connect_telegram'),
    # path('connect-telegram/done/<str:token>/<str:chat_id>/', views.finish_telegram_auth, name='finish_telegram_auth'),
    path('sw.js', TemplateView.as_view(template_name='sw.js', content_type='application/javascript'), name='sw.js'),
    # path('password-reset/', auth_views.PasswordResetView.as_view(template_name='registration/password_reset_form.html', form_class=TelegramPasswordResetForm), name='password_reset'),

    # path('password-reset/done/',
    #      auth_views.PasswordResetDoneView.as_view(template_name='registration/password_reset_done.html'),
    #      name='password_reset_done'),

    # path('password-reset-confirm/<uidb64>/<token>/',
    #      auth_views.PasswordResetConfirmView.as_view(template_name='registration/password_reset_confirm.html'),
    #      name='password_reset_confirm'),

    # path('password-reset-complete/',
    #      auth_views.PasswordResetCompleteView.as_view(template_name='registration/password_reset_complete.html'),
    #      name='password_reset_complete'),
    # path('password-change/',
    #      auth_views.PasswordChangeView.as_view(
    #          template_name='registration/password_change_form.html',
    #          success_url='/settings/'  # После успеха вернемся в настройки
    #      ),
    #      name='password_change'),

] + static(settings.STATIC_URL, document_root=settings.STATIC_ROOT)
urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
