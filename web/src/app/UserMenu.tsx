import { Link, useNavigate } from 'react-router-dom';
import { ChevronDownIcon, UserIcon } from '@/components/icons';
import { Popover } from '@/components/Popover';
import { useAuth } from '@/modules/auth/AuthProvider';

const itemClass =
  'flex min-h-touch w-full items-center rounded-control px-3 text-left text-small hover:bg-brand-subtle';

/** My profile, My privacy and Sign out. Also used inside the phone menu. */
export function UserMenuItems({ onDone }: { onDone: () => void }) {
  const { signOut } = useAuth();
  const navigate = useNavigate();
  return (
    <div className="flex flex-col">
      <Link to="/profile" className={itemClass} onClick={onDone} data-testid="menu-profile">
        My profile
      </Link>
      <Link to="/privacy" className={itemClass} onClick={onDone} data-testid="menu-privacy">
        My privacy
      </Link>
      <button
        type="button"
        className={itemClass}
        data-testid="menu-sign-out"
        onClick={() => {
          onDone();
          void signOut().then(() => navigate('/sign-in'));
        }}
      >
        Sign out
      </button>
    </div>
  );
}

export function UserMenu() {
  const { user } = useAuth();
  if (!user) return null;
  return (
    <Popover
      label={`Account menu for ${user.name}`}
      data-testid="user-menu"
      panelClassName="w-56"
      trigger={
        <>
          <UserIcon />
          <span className="hidden max-w-32 truncate text-small lg:inline">{user.name}</span>
          <ChevronDownIcon width="16" height="16" />
        </>
      }
      triggerClassName="px-2"
    >
      {(close) => (
        <>
          <p className="px-3 py-2 text-small text-text-muted">{user.name}</p>
          <UserMenuItems onDone={close} />
        </>
      )}
    </Popover>
  );
}
