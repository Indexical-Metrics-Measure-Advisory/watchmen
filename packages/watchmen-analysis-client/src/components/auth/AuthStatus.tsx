import React from 'react';
import { Loader2 } from 'lucide-react';
import { cn } from '@/lib/utils';

interface AuthStatusProps {
  title: string;
  description?: string;
  /** The reason as reported by the server, for whoever has to diagnose the failure. */
  detail?: string;
  actions?: React.ReactNode;
  /** Replaces the progress spinner by the given icon. */
  icon?: React.ReactNode;
  tone?: 'neutral' | 'danger';
}

/** Centred message block of the sign-in pages: a progress state, or a failure together with the way out. */
const AuthStatus: React.FC<AuthStatusProps> = ({ title, description, detail, actions, icon, tone = 'neutral' }) => (
  <div className="text-center">
    <div
      className={cn(
        'mx-auto mb-5 flex h-12 w-12 items-center justify-center rounded-full',
        tone === 'danger' ? 'bg-destructive/10 text-destructive' : 'bg-primary/10 text-primary',
      )}
    >
      {icon ?? <Loader2 className="h-6 w-6 animate-spin" />}
    </div>
    <h1 className="text-2xl font-semibold tracking-tight">{title}</h1>
    {description && <p className="mt-2 text-sm text-muted-foreground">{description}</p>}
    {detail && <p className="mt-3 break-words rounded-md bg-muted px-3 py-2 text-xs text-muted-foreground">{detail}</p>}
    {actions && <div className="mt-6 flex flex-col gap-2">{actions}</div>}
  </div>
);

export default AuthStatus;
