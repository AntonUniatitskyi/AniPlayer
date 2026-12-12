from django.urls import path, include
from rest_framework.routers import DefaultRouter
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView


from . import views

app_name = 'api'

router = DefaultRouter()
router.register('anime', views.AnimeTitleViewSet, basename='anime-api')
router.register('library', views.UserLibraryViewSet, basename='user-library-api')

urlpatterns = [
    path('', include(router.urls)),
    path('auth/register/', views.register_view, name='register'),
    path('auth/login/', views.CustomTokenObtainPairView.as_view(), name='token_obtain_pair'),
    path('auth/refresh/', TokenRefreshView.as_view(), name='token_refresh'),
    path('profile/', views.profile_view, name='profile'),
    path('history/', views.history_view, name='history'),
    path('save-progress/', views.save_progress, name='save_progress'),
    path('subscribe/', views.toggle_subscription, name='toggle_subscription'),
    path('subscriptions/', views.my_subscriptions, name='my_subscriptions'),
    path('stream/<slug:slug>/', views.kodik_link, name='kodik_link'),
    path('translations/<slug:slug>/', views.kodik_translations, name='kodik_translations'),
    path('wrapped/', views.wrapped_data_api, name='wrapped'),
    path('anime/<slug:slug>/user-data/', views.anime_user_data, name='anime_user_data'),
    path('auth/password/change/', views.PasswordChangeView.as_view(), name='api-password-change'),
    path('auth/password/reset/', views.PasswordResetRequestView.as_view(), name='api-password-reset'),
    path('auth/password/reset/confirm/', views.PasswordResetConfirmView.as_view(), name='api-password-reset-confirm'),
    path('profile/telegram/', views.TelegramLinkView.as_view(), name='api-profile-telegram'),
]