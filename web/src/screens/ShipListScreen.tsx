import DirectionsBoatIcon from '@mui/icons-material/DirectionsBoat';
import Box from '@mui/material/Box';
import Card from '@mui/material/Card';
import CardActionArea from '@mui/material/CardActionArea';
import Chip from '@mui/material/Chip';
import Container from '@mui/material/Container';
import Stack from '@mui/material/Stack';
import Typography from '@mui/material/Typography';

import {Header} from '../Header';
import {ships} from '../ships';
import {routeHref} from '../useHashRoute';
import {useScreenFocus} from '../useScreenFocus';

// Which JoCo Cruise sailed (or will sail) on each ship, as a colored tag on its card.
const sailings: Record<string, {label: string; bg: string; fg: string}> = {
  'hal-na': {label: 'JoCo Cruise 2026', bg: 'rgb(198, 40, 40)', fg: 'white'},
  'hal-ed': {label: 'JoCo Cruise 2027', bg: 'rgb(46, 125, 50)', fg: 'white'},
  'hal-ko': {label: 'JoCo Cruise 2028', bg: 'rgb(253, 216, 53)', fg: 'rgb(25, 28, 30)'},
};

export const ShipListScreen = () => {
  const headingRef = useScreenFocus();

  return (
    <Box sx={{display: 'flex', flexDirection: 'column', minHeight: '100svh'}}>
      <Header title="Deck Maps" />
      <Container component="main" maxWidth="sm" sx={{py: {xs: 3, sm: 6}}}>
        <Typography
          ref={headingRef}
          tabIndex={-1}
          variant="h2"
          sx={{fontSize: {xs: '2rem', sm: '2.75rem'}, fontWeight: 700, mb: 1, outline: 'none'}}>
          Pick a ship
        </Typography>
        <Typography color="text.secondary" sx={{mb: 3}}>
          Browse every deck, then pick a cabin category to see where those rooms are.
        </Typography>
        <Stack spacing={2}>
          {ships.map(ship => (
            <Card key={ship.id} variant="outlined">
              <CardActionArea
                href={routeHref({shipId: ship.id})}
                sx={{display: 'flex', alignItems: 'center', justifyContent: 'flex-start', gap: 2, p: 2}}>
                <Box
                  sx={{
                    width: 56,
                    height: 56,
                    flexShrink: 0,
                    borderRadius: 2,
                    display: 'grid',
                    placeItems: 'center',
                    bgcolor: 'primary.main',
                    color: 'primary.contrastText',
                  }}>
                  <DirectionsBoatIcon />
                </Box>
                <Box sx={{flexGrow: 1}}>
                  <Typography variant="h3" sx={{fontSize: '1.375rem', fontWeight: 600}}>
                    {ship.name}
                  </Typography>
                  <Typography color="text.secondary">Holland America Line</Typography>
                </Box>
                {sailings[ship.id] && (
                  <Chip
                    label={sailings[ship.id].label}
                    size="small"
                    sx={{bgcolor: sailings[ship.id].bg, color: sailings[ship.id].fg, fontWeight: 600}}
                  />
                )}
              </CardActionArea>
            </Card>
          ))}
        </Stack>
      </Container>
    </Box>
  );
};
