
import React, { useEffect, useMemo, useRef, useState } from 'react';
import { useForm } from 'react-hook-form';
import { zodResolver } from '@hookform/resolvers/zod';
import * as z from 'zod';
import { useNavigate } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import { AlertTriangle, Loader2 } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import AuthShell from '@/components/auth/AuthShell';
import AuthStatus from '@/components/auth/AuthStatus';
import { useAuth } from '@/contexts/AuthContext';
import { AccountUnavailableError, LoginCredentials, SSOTypes } from '@/services/authService';
import { useToast } from '@/hooks/use-toast';
import { takeReturnPath } from '@/utils/authNavigation';

type LoginFormData = {
  username: string;
  password: string;
};

const Login: React.FC = () => {
  const { login, loginConfig, loadLoginConfiguration, handleSSOLogin, isLoading: authLoading } = useAuth();
  const navigate = useNavigate();
  const { toast } = useToast();
  const { t, i18n } = useTranslation('auth');
  const language = i18n.resolvedLanguage ?? i18n.language;
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [ssoUnavailable, setSsoUnavailable] = useState(false);
  // the redirect leaves the page, start it once even if the effect runs again in the meantime
  const ssoRedirectStarted = useRef(false);

  // validation messages follow the selected language: `t` keeps its identity across a language switch,
  // so the messages are resolved through a translator bound to that language
  const tAuth = useMemo(() => i18n.getFixedT(language, 'auth'), [i18n, language]);
  const loginSchema = useMemo(
    () =>
      z.object({
        username: z.string().trim().min(1, tAuth('usernameRequired')),
        password: z.string().min(1, tAuth('passwordRequired')),
      }),
    [tAuth],
  );

  const {
    register,
    handleSubmit,
    formState: { errors },
  } = useForm<LoginFormData>({
    resolver: zodResolver(loginSchema),
  });

  // single sign-on replaces the form: go straight to the identity provider
  useEffect(() => {
    if (authLoading || !loginConfig || loginConfig.method === SSOTypes.DOLL || ssoRedirectStarted.current) {
      return;
    }
    if (!loginConfig.url) {
      setSsoUnavailable(true);
      return;
    }
    ssoRedirectStarted.current = true;
    void handleSSOLogin(loginConfig.url);
  }, [authLoading, loginConfig, handleSSOLogin]);

  const onSubmit = async (data: LoginFormData) => {
    setIsSubmitting(true);
    try {
      await login(data as LoginCredentials);
      toast({
        title: t('signedIn'),
        description: t('signedInDescription'),
      });
      // back to the page the visitor was sent away from, if any
      navigate(takeReturnPath(), { replace: true });
    } catch (error) {
      console.error('Login failed:', error);
      toast({
        title: t('signInFailed'),
        description: error instanceof AccountUnavailableError
          ? t('accountUnavailable')
          : (error instanceof Error && error.message) || t('signInFailedDescription'),
        variant: 'destructive',
      });
    } finally {
      setIsSubmitting(false);
    }
  };

  const retrySso = async () => {
    setSsoUnavailable(false);
    await loadLoginConfiguration();
  };

  if (authLoading || !loginConfig) {
    return (
      <AuthShell>
        <AuthStatus title={t('loading')} />
      </AuthShell>
    );
  }

  if (loginConfig.method !== SSOTypes.DOLL) {
    return (
      <AuthShell>
        {ssoUnavailable ? (
          <AuthStatus
            tone="danger"
            icon={<AlertTriangle className="h-6 w-6" />}
            title={t('sso.failedTitle')}
            description={t('sso.missingUrl')}
            actions={<Button onClick={retrySso}>{t('sso.retry')}</Button>}
          />
        ) : (
          <AuthStatus title={t('sso.redirecting')} />
        )}
      </AuthShell>
    );
  }

  return (
    <AuthShell>
      <form onSubmit={handleSubmit(onSubmit)} noValidate className="space-y-6">
        <div className="space-y-1">
          <h1 className="text-2xl font-semibold tracking-tight">{t('title')}</h1>
          <p className="text-sm text-muted-foreground">{t('subtitle')}</p>
        </div>

        <div className="space-y-4">
          <div className="space-y-2">
            <Label htmlFor="username">{t('username')}</Label>
            <Input
              id="username"
              type="text"
              autoComplete="username"
              autoFocus
              placeholder={t('usernamePlaceholder')}
              aria-invalid={!!errors.username}
              aria-describedby={errors.username ? 'username-error' : undefined}
              {...register('username')}
              disabled={isSubmitting}
            />
            {errors.username && (
              <p id="username-error" role="alert" className="text-sm text-destructive">{errors.username.message}</p>
            )}
          </div>

          <div className="space-y-2">
            <Label htmlFor="password">{t('password')}</Label>
            <Input
              id="password"
              type="password"
              autoComplete="current-password"
              placeholder={t('passwordPlaceholder')}
              aria-invalid={!!errors.password}
              aria-describedby={errors.password ? 'password-error' : undefined}
              {...register('password')}
              disabled={isSubmitting}
            />
            {errors.password && (
              <p id="password-error" role="alert" className="text-sm text-destructive">{errors.password.message}</p>
            )}
          </div>
        </div>

        <Button type="submit" className="w-full" disabled={isSubmitting}>
          {isSubmitting && <Loader2 className="h-4 w-4 animate-spin" />}
          {isSubmitting ? t('submitting') : t('submit')}
        </Button>
      </form>
    </AuthShell>
  );
};

export default Login;
