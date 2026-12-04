import React, { useEffect, useRef, useState } from 'react';
import { useNavigate, useSearchParams } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import { AlertTriangle } from 'lucide-react';
import AuthShell from '@/components/auth/AuthShell';
import AuthStatus from '@/components/auth/AuthStatus';
import { Button } from '@/components/ui/button';
import { useAuth } from '@/contexts/AuthContext';
import { useToast } from '@/hooks/use-toast';
import { takeReturnPath } from '@/utils/authNavigation';
import { InvalidSsoCallbackError, SsoProvider } from '@/utils/ssoCallback';
import { AccountUnavailableError } from '@/services/authService';

interface SsoCallbackProps {
  provider: SsoProvider;
}

/**
 * Landing page of a SAML2 / OIDC sign-in: the identity provider sends the browser back here,
 * the response is exchanged for a token and the user continues to the page he came from.
 */
const SsoCallback: React.FC<SsoCallbackProps> = ({ provider }) => {
  const { completeSsoLogin, isLoading } = useAuth();
  const [searchParams] = useSearchParams();
  const navigate = useNavigate();
  const { toast } = useToast();
  const { t } = useTranslation('auth');
  // the provider's response is consumed once per attempt (an OIDC code cannot be reused)
  const [attempt, setAttempt] = useState(0);
  const handledAttempt = useRef(-1);
  const [failure, setFailure] = useState<Error | null>(null);

  useEffect(() => {
    // wait for the start-up check of a stored token, so that it cannot clear the session being established here
    if (isLoading || handledAttempt.current === attempt) {
      return;
    }
    handledAttempt.current = attempt;

    const run = async () => {
      try {
        await completeSsoLogin(provider, searchParams);
        toast({ title: t('signedIn'), description: t('signedInDescription') });
        navigate(takeReturnPath(), { replace: true });
      } catch (error) {
        console.error('SSO sign-in failed:', error);
        setFailure(error instanceof Error ? error : new Error(String(error)));
      }
    };
    void run();
  }, [isLoading, attempt, completeSsoLogin, provider, searchParams, navigate, toast, t]);

  if (failure) {
    const incomplete = failure instanceof InvalidSsoCallbackError;
    return (
      <AuthShell>
        <AuthStatus
          tone="danger"
          icon={<AlertTriangle className="h-6 w-6" />}
          title={t('sso.failedTitle')}
          description={
            incomplete
              ? t('sso.incomplete')
              : failure instanceof AccountUnavailableError
                ? t('accountUnavailable')
                : t('sso.rejected')
          }
          detail={incomplete ? undefined : failure.message}
          actions={
            <>
              {/* runs the same response through the exchange again, which is enough for a transient failure */}
              <Button onClick={() => { setFailure(null); setAttempt((current) => current + 1); }}>
                {t('sso.tryAgain')}
              </Button>
              <Button variant="outline" onClick={() => navigate('/login', { replace: true })}>
                {t('sso.startOver')}
              </Button>
            </>
          }
        />
      </AuthShell>
    );
  }

  return (
    <AuthShell>
      <AuthStatus title={t('sso.working')} />
    </AuthShell>
  );
};

export default SsoCallback;
