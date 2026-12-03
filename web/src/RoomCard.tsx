import AccessibleIcon from '@mui/icons-material/Accessible';
import BathtubIcon from '@mui/icons-material/Bathtub';
import BedIcon from '@mui/icons-material/Bed';
import CloseIcon from '@mui/icons-material/Close';
import DeckIcon from '@mui/icons-material/Deck';
import FenceIcon from '@mui/icons-material/Fence';
import InfoOutlinedIcon from '@mui/icons-material/InfoOutlined';
import LinkIcon from '@mui/icons-material/Link';
import ShowerIcon from '@mui/icons-material/Shower';
import VisibilityOffIcon from '@mui/icons-material/VisibilityOff';
import WindowIcon from '@mui/icons-material/Window';
import Box from '@mui/material/Box';
import Chip from '@mui/material/Chip';
import IconButton from '@mui/material/IconButton';
import Link from '@mui/material/Link';
import Paper from '@mui/material/Paper';
import Typography from '@mui/material/Typography';
import type {ReactNode} from 'react';

import type {Deck, Label, Ship, StateroomFeature} from './ships';

const capitalize = (text: string) => text.charAt(0).toUpperCase() + text.slice(1);

const featureIcon = (key: string): ReactNode => {
  if (key.startsWith('accessible')) return <AccessibleIcon />;
  if (key === 'connecting') return <LinkIcon />;
  if (/^(quad|triple|double)/.test(key)) return <BedIcon />;
  if (key.endsWith('_view')) return <VisibilityOffIcon />;
  if (key === 'shower_only') return <ShowerIcon />;
  if (key.includes('sink') || key.includes('tub')) return <BathtubIcon />;
  if (key.includes('window')) return <WindowIcon />;
  if (key.includes('railing')) return <FenceIcon />;
  if (key.includes('verandah')) return <DeckIcon />;
  return <InfoOutlinedIcon />;
};

// Accessibility first, then sleeping arrangements, then the rest in legend order.
const featureRank = (feature: StateroomFeature, index: number) =>
  (feature.group === 'accessibility' ? 0 : /^(quad|triple|double)/.test(feature.key) ? 1000 : 2000) + index;

const formatArea = (area: NonNullable<Ship['staterooms']['categories'][string]['area']>) =>
  [
    area.min === area.max ? `About ${area.min.toLocaleString()}` : `${area.min.toLocaleString()}–${area.max.toLocaleString()}`,
    'sq ft',
    area.note,
  ]
    .filter(Boolean)
    .join(' ');

interface RoomCardProps {
  ship: Ship;
  deck: Deck;
  label: Label;
  /** "$1,234 pp for 2 guests", "Sold out", or nothing when this sailing isn't priced. */
  price?: string;
  /** Jump to a connecting room. */
  onShowRoom?: (id: string) => void;
  onClose?: () => void;
}

/** Everything the deck plans say about one stateroom. */
export const RoomCard = ({ship, deck, label, price, onShowRoom, onClose}: RoomCardProps) => {
  const {features: legend, categories} = ship.staterooms;
  const category = label.category ? categories[label.category] : undefined;
  const number = `${label.number}${label.suffix ?? ''}`;
  const features = legend
    .map((feature, i) => ({feature, rank: featureRank(feature, i)}))
    .filter(({feature}) => label.features?.includes(feature.key))
    .sort((a, b) => a.rank - b.rank)
    .map(({feature}) => feature);
  const where = [`Deck ${deck.number}`, deck.name, label.side !== 'center' && capitalize(label.side), label.region]
    .filter(Boolean)
    .join(' · ');

  return (
    <Paper elevation={8} sx={{width: 320, maxWidth: 'calc(100vw - 32px)', p: 2, pt: 1.5}}>
      <Box sx={{display: 'flex', alignItems: 'center', gap: 1}}>
        <Typography component="h3" variant="h6" sx={{fontWeight: 700, flexGrow: 1}}>
          Stateroom {number}
        </Typography>
        {label.category && <Chip label={label.category} size="small" sx={{fontWeight: 700}} />}
        {onClose && (
          <IconButton size="small" edge="end" onClick={onClose} aria-label="Close">
            <CloseIcon fontSize="small" />
          </IconButton>
        )}
      </Box>
      <Typography variant="body2" color="text.secondary">
        {where}
      </Typography>
      {(category || price) && (
        <Typography variant="body2" sx={{mt: 1, fontWeight: 600}}>
          {[category?.name, price].filter(Boolean).join(' · ')}
        </Typography>
      )}

      {features.length > 0 && (
        <Box component="ul" sx={{listStyle: 'none', p: 0, m: 0, mt: 1.5, display: 'grid', gap: 1}}>
          {features.map(feature => {
            const note = label.featureNotes?.[feature.key];
            const connects = feature.key === 'connecting' ? (label.connectsTo ?? []) : [];
            return (
              <Box
                component="li"
                key={feature.key}
                sx={{
                  display: 'flex',
                  gap: 1,
                  alignItems: 'flex-start',
                  '& > svg': {
                    fontSize: 20,
                    mt: '1px',
                    color: feature.group === 'accessibility' ? 'primary.main' : 'text.secondary',
                  },
                }}>
                {featureIcon(feature.key)}
                <Box>
                  <Typography variant="body2" sx={{fontWeight: feature.group === 'accessibility' ? 600 : 400}}>
                    {feature.label}
                    {connects.length > 0 && (
                      <>
                        {' '}
                        to{' '}
                        {connects.map((id, i) => (
                          <span key={id}>
                            {i > 0 && ', '}
                            {onShowRoom ? (
                              <Link component="button" variant="body2" onClick={() => onShowRoom(id)} sx={{verticalAlign: 'baseline'}}>
                                {id}
                              </Link>
                            ) : (
                              id
                            )}
                          </span>
                        ))}
                      </>
                    )}
                  </Typography>
                  {note && (
                    <Typography variant="caption" color="text.secondary" component="div">
                      {note}
                    </Typography>
                  )}
                </Box>
              </Box>
            );
          })}
        </Box>
      )}

      {[...(label.notes ?? []), ...(category?.notes ?? [])].map(note => (
        <Typography key={note} variant="body2" sx={{mt: 1.5}}>
          {note}
        </Typography>
      ))}

      {category && (
        <Box sx={{mt: 1.5, pt: 1.5, borderTop: 1, borderColor: 'divider'}}>
          <Typography variant="caption" color="text.secondary" component="div">
            {category.section ? `${category.section}: ` : ''}
            {category.description}
          </Typography>
          {category.area && (
            <Typography variant="caption" color="text.secondary" component="div" sx={{mt: 0.5}}>
              {formatArea(category.area)}
            </Typography>
          )}
        </Box>
      )}
    </Paper>
  );
};
