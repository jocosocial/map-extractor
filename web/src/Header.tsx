import ArrowBackIcon from '@mui/icons-material/ArrowBack';
import AppBar from '@mui/material/AppBar';
import IconButton from '@mui/material/IconButton';
import Toolbar from '@mui/material/Toolbar';
import Typography from '@mui/material/Typography';
import {type ReactNode} from 'react';

import {twitarrPrimary} from './theme';

interface HeaderProps {
  /** Left out while something else (the phone search box) takes over the bar. */
  title?: string;
  backHref?: string;
  children?: ReactNode;
}

export const Header = ({title, backHref, children}: HeaderProps) => (
  <AppBar position="static" elevation={0} enableColorOnDark sx={{bgcolor: twitarrPrimary, color: 'white'}}>
    <Toolbar sx={{gap: 1}}>
      {backHref && (
        <IconButton href={backHref} color="inherit" edge="start" aria-label="All ships" sx={{width: 48, height: 48}}>
          <ArrowBackIcon />
        </IconButton>
      )}
      {title && (
        <Typography component="h1" variant="h6" noWrap sx={{fontWeight: 600, flexGrow: 1}}>
          {title}
        </Typography>
      )}
      {children}
    </Toolbar>
  </AppBar>
);
