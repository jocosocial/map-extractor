import CloseIcon from '@mui/icons-material/Close';
import Box from '@mui/material/Box';
import Button from '@mui/material/Button';
import ButtonBase from '@mui/material/ButtonBase';
import Checkbox from '@mui/material/Checkbox';
import Dialog from '@mui/material/Dialog';
import Drawer from '@mui/material/Drawer';
import IconButton from '@mui/material/IconButton';
import List from '@mui/material/List';
import ListItemButton from '@mui/material/ListItemButton';
import ListItemIcon from '@mui/material/ListItemIcon';
import ListItemText from '@mui/material/ListItemText';
import ListSubheader from '@mui/material/ListSubheader';
import ToggleButton from '@mui/material/ToggleButton';
import ToggleButtonGroup from '@mui/material/ToggleButtonGroup';
import Typography from '@mui/material/Typography';
import {useState} from 'react';

import {familyCabins, maxGuests, soloCodes, type CabinCategory, type CategoryGroup} from './categories';

const currency = new Intl.NumberFormat('en-US', {style: 'currency', currency: 'USD', maximumFractionDigits: 0});

export const guestsLabel = (guests: number) => `${guests} ${guests === 1 ? 'guest' : 'guests'}`;

/** Per-person price for this many guests, or undefined if the category isn't sold that way. */
export const pricePerPerson = (category: CabinCategory, guests: number) => category.perGuest?.[guests - 1] ?? undefined;

export const formatPrice = (amount: number) => currency.format(amount);

const CategoryPrice = ({category, guests}: {category: CabinCategory; guests: number}) => {
  if (category.soldOut) {
    return (
      <Typography variant="body2" color="text.secondary" sx={{fontWeight: 600}}>
        Sold out
      </Typography>
    );
  }
  if (!category.perGuest) return null; // ship has no pricing at all
  if (!category.perGuest.length) {
    // Priced on request (the 2028 Pinnacle Suite says "contact us").
    return (
      <Typography variant="caption" color="text.secondary">
        Contact JoCo
      </Typography>
    );
  }
  const each = pricePerPerson(category, guests);
  if (each === undefined) {
    return (
      <Typography variant="caption" color="text.secondary" sx={{textAlign: 'right'}}>
        Not for {guestsLabel(guests)}
      </Typography>
    );
  }
  return (
    <Typography variant="body2" color="text.secondary" sx={{textAlign: 'right', flexShrink: 0}}>
      {formatPrice(each)} pp
      {guests > 1 && (
        <Typography component="span" variant="caption" sx={{display: 'block'}}>
          {formatPrice(Math.round(each * guests))} total
        </Typography>
      )}
    </Typography>
  );
};

interface CategoryPickerProps {
  open: boolean;
  onClose: () => void;
  groups: CategoryGroup[];
  /** Picked categories, in pick order. */
  selected: string[];
  onToggle: (code: string) => void;
  /** Cabin filters (accessible, connecting...) this ship has cabins for, and how many each. */
  filters: {key: string; name: string; description: string; count: number}[];
  /** Replaces the selection. */
  onSelectMany: (codes: string[]) => void;
  onClear: () => void;
  /** Outline color of a picked category. */
  colorOf: (code: string) => string | undefined;
  /** Which sailing the prices are for, shown under the title. */
  subtitle?: string;
  /** How many guests the prices are for. */
  guests: number;
  onGuestsChange: (guests: number) => void;
  /** Bottom sheet on phones, side panel on wider screens. */
  anchor: 'bottom' | 'right';
}

export const CategoryPicker = ({
  open,
  onClose,
  groups,
  selected,
  onToggle,
  onSelectMany,
  filters,
  onClear,
  colorOf,
  subtitle,
  guests,
  onGuestsChange,
  anchor,
}: CategoryPickerProps) => {
  // Ships without JoCo pricing get one catch-all list; a heading over it would say nothing.
  const ungrouped = groups.length === 1 && !groups[0].named;
  const most = maxGuests(groups);
  const [photo, setPhoto] = useState<CategoryGroup | null>(null);
  // A section's or quick pick's box adds all of its categories, or removes them if they're all
  // already picked. Returns whether it added.
  const toggleCodes = (codes: string[]) => {
    const missing = codes.filter(code => !selected.includes(code));
    if (missing.length) onSelectMany([...selected, ...missing]);
    else onSelectMany(selected.filter(code => !codes.includes(code)));
    return missing.length > 0;
  };
  const toggleGroup = (group: CategoryGroup) => toggleCodes(group.categories.map(c => c.code));
  const boxState = (codes: string[]) => {
    const count = codes.filter(code => selected.includes(code)).length;
    return {checked: count === codes.length, indeterminate: count > 0 && count < codes.length};
  };
  const solo = soloCodes(groups);
  const family = familyCabins(groups);
  const quickPicks = [
    {
      name: 'Solo Categories',
      codes: solo,
      description: 'sold for one guest only',
      // Adding solo or family cabins also shows their prices.
      guests: 1,
    },
    {
      name: 'Family Categories',
      codes: family.codes,
      description: `up to ${family.guests} guests`,
      guests: family.guests,
    },
    // These pick individual cabins, not categories; each is one key in the selection.
    ...filters.map(filter => ({
      name: filter.name,
      codes: filter.count ? [filter.key] : [],
      description: filter.description,
      detail: `${filter.count} ${filter.count === 1 ? 'cabin' : 'cabins'} · ${filter.description}`,
      guests: undefined,
    })),
  ].filter(pick => pick.codes.length > 0);

  return (
    <Drawer
      anchor={anchor}
      open={open}
      onClose={onClose}
      slotProps={{
        paper: {
          sx:
            anchor === 'bottom'
              ? {maxHeight: '80svh', borderTopLeftRadius: 22, borderTopRightRadius: 22}
              : {width: 360, maxWidth: '100vw'},
        },
      }}>
      <Box sx={{display: 'flex', alignItems: 'center', px: 2, pt: 2, pb: 1}}>
        <Box sx={{flexGrow: 1}}>
          <Typography id="category-picker-title" variant="h6" component="h2" sx={{fontWeight: 600}}>
            Cabin categories
          </Typography>
          {subtitle && (
            <Typography variant="caption" color="text.secondary">
              {subtitle}
            </Typography>
          )}
        </Box>
        {selected.length > 0 && (
          <Button onClick={onClear} sx={{minHeight: 36, px: 1.5}}>
            Clear
          </Button>
        )}
        <IconButton onClick={onClose} aria-label="Close" edge="end">
          <CloseIcon />
        </IconButton>
      </Box>
      {most > 0 && (
        <Box sx={{display: 'flex', alignItems: 'center', gap: 1.5, px: 2, pb: 1.5}}>
          <Typography id="guest-count-label" variant="body2" sx={{fontWeight: 600}}>
            Prices for
          </Typography>
          <ToggleButtonGroup
            exclusive
            size="small"
            value={guests}
            onChange={(_, value: number | null) => value && onGuestsChange(value)}
            aria-labelledby="guest-count-label">
            {Array.from({length: most}, (_, i) => i + 1).map(n => (
              <ToggleButton key={n} value={n} aria-label={guestsLabel(n)} sx={{px: 1.5, minWidth: 40}}>
                {n}
              </ToggleButton>
            ))}
          </ToggleButtonGroup>
          <Typography variant="body2" color="text.secondary">
            {guests === 1 ? 'guest' : 'guests'}
          </Typography>
        </Box>
      )}
      <List aria-labelledby="category-picker-title" sx={{pt: 0, overflowY: 'auto'}}>
        {quickPicks.length > 0 && (
          <li>
            <List disablePadding>
              <ListSubheader sx={{lineHeight: 1.3, py: 1.25, bgcolor: 'background.paper'}}>
                <Typography component="span" sx={{display: 'block', fontWeight: 700, color: 'text.primary'}}>
                  Quick access
                </Typography>
              </ListSubheader>
              {quickPicks.map(pick => (
                <ListItemButton
                  key={pick.name}
                  role="checkbox"
                  aria-checked={boxState(pick.codes).checked}
                  onClick={() => {
                    if (toggleCodes(pick.codes) && pick.guests) onGuestsChange(pick.guests);
                  }}
                  sx={{pl: 1.5}}>
                  <ListItemIcon sx={{minWidth: 44}}>
                    <Checkbox
                      edge="start"
                      {...boxState(pick.codes)}
                      tabIndex={-1}
                      disableRipple
                      slotProps={{input: {'aria-hidden': true}}}
                    />
                  </ListItemIcon>
                  <ListItemText
                    primary={pick.name}
                    secondary={'detail' in pick ? pick.detail : `${pick.codes.join(', ')} · ${pick.description}`}
                    slotProps={{primary: {sx: {fontWeight: 600}}}}
                  />
                </ListItemButton>
              ))}
            </List>
          </li>
        )}
        {ungrouped && (
          <ListSubheader sx={{lineHeight: 1.4, py: 1.25, bgcolor: 'background.paper'}}>
            <Typography component="span" variant="caption" sx={{color: 'text.secondary'}}>
              JoCo Cruise hasn't published pricing for this ship, so categories are listed by code.
            </Typography>
          </ListSubheader>
        )}
        {groups.map(group => (
          <li key={group.name}>
            <List disablePadding>
              <ListSubheader
                sx={{
                  lineHeight: 1.3,
                  py: 1.25,
                  bgcolor: 'background.paper',
                  display: ungrouped ? 'none' : 'flex',
                  alignItems: 'center',
                  gap: 1.5,
                }}>
                <Checkbox
                  edge="start"
                  {...boxState(group.categories.map(c => c.code))}
                  onChange={() => toggleGroup(group)}
                  slotProps={{input: {'aria-label': `All ${group.name} categories`}}}
                  sx={{ml: -2, mr: -0.5}}
                />
                {group.image && (
                  <ButtonBase
                    onClick={() => setPhoto(group)}
                    aria-label={`Show a photo of the ${group.name}`}
                    sx={{flexShrink: 0, borderRadius: 1.5, overflow: 'hidden'}}>
                    <Box
                      component="img"
                      src={group.image}
                      alt=""
                      loading="lazy"
                      sx={{display: 'block', width: 64, height: 44, objectFit: 'cover'}}
                    />
                  </ButtonBase>
                )}
                <Box>
                  <Typography component="span" sx={{display: 'block', fontWeight: 700, color: 'text.primary'}}>
                    {group.name}
                  </Typography>
                  {group.detail && (
                    <Typography component="span" variant="caption" sx={{color: 'text.secondary'}}>
                      {group.detail}
                    </Typography>
                  )}
                </Box>
              </ListSubheader>
              {group.categories.map(category => {
                const checked = selected.includes(category.code);
                const color = colorOf(category.code);
                return (
                  <ListItemButton
                    key={category.code}
                    role="checkbox"
                    aria-checked={checked}
                    onClick={() => onToggle(category.code)}
                    sx={{pl: 1.5}}>
                    <ListItemIcon sx={{minWidth: 44}}>
                      <Checkbox
                        edge="start"
                        checked={checked}
                        tabIndex={-1}
                        disableRipple
                        slotProps={{input: {'aria-hidden': true}}}
                        sx={color ? {'&.Mui-checked': {color}} : undefined}
                      />
                    </ListItemIcon>
                    <ListItemText
                      primary={category.code}
                      slotProps={{primary: {sx: {fontWeight: 600}}}}
                      secondary={`${category.cabinCount} ${category.cabinCount === 1 ? 'cabin' : 'cabins'}`}
                    />
                    <CategoryPrice category={category} guests={guests} />
                  </ListItemButton>
                );
              })}
            </List>
          </li>
        ))}
      </List>
      <PhotoLightbox group={photo} onClose={() => setPhoto(null)} />
    </Drawer>
  );
};

/** A cabin type's photo at full size. Tap anywhere or press Escape to close. */
const PhotoLightbox = ({group, onClose}: {group: CategoryGroup | null; onClose: () => void}) => (
  <Dialog
    open={!!group}
    onClose={onClose}
    maxWidth={false}
    aria-label={group ? `Photo of the ${group.name}` : undefined}
    slotProps={{
      paper: {sx: {bgcolor: 'transparent', boxShadow: 'none', m: 2, maxWidth: 'none', overflow: 'visible'}},
      backdrop: {sx: {bgcolor: 'rgba(0, 0, 0, 0.85)'}},
    }}>
    {group?.image && (
      <Box onClick={onClose} sx={{position: 'relative', cursor: 'zoom-out'}}>
        <Box
          component="img"
          src={group.image}
          alt={`${group.name} stateroom`}
          sx={{
            display: 'block',
            maxWidth: 'calc(100vw - 32px)',
            maxHeight: 'calc(100svh - 96px)',
            borderRadius: 2,
          }}
        />
        <Typography sx={{color: 'white', mt: 1, fontWeight: 600}}>
          {group.name}
          {group.detail && (
            <Typography component="span" variant="body2" sx={{color: 'rgba(255, 255, 255, 0.75)', ml: 1}}>
              {group.detail}
            </Typography>
          )}
        </Typography>
        <IconButton
          onClick={onClose}
          aria-label="Close photo"
          sx={{position: 'absolute', top: 8, right: 8, bgcolor: 'rgba(0, 0, 0, 0.5)', color: 'white', '&:hover': {bgcolor: 'rgba(0, 0, 0, 0.7)'}}}>
          <CloseIcon />
        </IconButton>
      </Box>
    )}
  </Dialog>
);
