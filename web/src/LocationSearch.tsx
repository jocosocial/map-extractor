import SearchIcon from '@mui/icons-material/Search';
import Autocomplete from '@mui/material/Autocomplete';
import Box from '@mui/material/Box';
import InputAdornment from '@mui/material/InputAdornment';
import TextField from '@mui/material/TextField';
import Typography from '@mui/material/Typography';

import type {Label, Ship} from './ships';

/** Something on the plans worth searching for: a stateroom or a named venue. */
export interface Place {
  key: string;
  /** Index into ship.decks. */
  deckIndex: number;
  label: Label;
  primary: string;
  secondary: string;
  /** Normalized text the query is matched against. */
  haystack: string;
  /** The stateroom number, for exact-number ranking. */
  number?: string;
}

const normalize = (text: string) =>
  text
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, ' ')
    .trim();

const capitalize = (text: string) => text.charAt(0).toUpperCase() + text.slice(1);

const where = (deckNumber: number, label: Label) =>
  [`Deck ${deckNumber}`, label.side !== 'center' && capitalize(label.side), label.region].filter(Boolean).join(', ');

/** Every stateroom and venue on the ship. Elevators and restrooms are left out: hundreds, all alike. */
export const buildPlaces = (ship: Ship): Place[] =>
  ship.decks.flatMap((deck, deckIndex) =>
    deck.labels.flatMap((label, i): Place[] => {
      const key = `${deck.number}-${i}`;
      if (label.kind === 'cabin') {
        const number = `${label.number}${label.suffix ?? ''}`;
        return [
          {
            key,
            deckIndex,
            label,
            number: number.toLowerCase(),
            primary: `Stateroom ${number}`,
            secondary: [label.category, where(deck.number, label)].filter(Boolean).join(' · '),
            haystack: normalize(`${number} ${label.raw} ${label.category ?? ''}`),
          },
        ];
      }
      if (label.kind === 'venue') {
        const aliases = label.aliases ?? [];
        return [
          {
            key,
            deckIndex,
            label,
            primary: label.name,
            secondary: [where(deck.number, label), aliases.length && `also ${aliases.join(', ')}`]
              .filter(Boolean)
              .join(' · '),
            haystack: normalize([label.name, label.raw, ...aliases].join(' ')),
          },
        ];
      }
      return [];
    }),
  );

const MAX_RESULTS = 50;

/**
 * Every word of the query has to appear somewhere in a place's text. Exact stateroom numbers come
 * first, then places with a word starting with the query, then other matches, in deck order.
 */
export const searchPlaces = (places: Place[], query: string): Place[] => {
  const q = normalize(query);
  if (!q) return [];
  const words = q.split(' ');
  const rank = (place: Place) => {
    if (place.number === q || normalize(place.primary) === q) return 0;
    if (` ${place.haystack}`.includes(` ${q}`)) return 1;
    return 2;
  };
  return places
    .filter(place => words.every(word => place.haystack.includes(word)))
    .map(place => ({place, rank: rank(place)}))
    .sort((a, b) => a.rank - b.rank || a.place.deckIndex - b.place.deckIndex)
    .slice(0, MAX_RESULTS)
    .map(({place}) => place);
};

interface LocationSearchProps {
  places: Place[];
  value: Place | null;
  onChange: (place: Place | null) => void;
  autoFocus?: boolean;
}

/** Search box for the dark app bar. */
export const LocationSearch = ({places, value, onChange, autoFocus}: LocationSearchProps) => (
  <Autocomplete
    options={places}
    value={value}
    onChange={(_, place) => onChange(place)}
    filterOptions={(options, {inputValue}) => searchPlaces(options, inputValue)}
    getOptionLabel={place => place.primary}
    getOptionKey={place => place.key}
    isOptionEqualToValue={(a, b) => a.key === b.key}
    autoHighlight
    noOptionsText="No rooms or places match"
    sx={{flexGrow: 1, maxWidth: {sm: 360}}}
    slotProps={{popper: {sx: {minWidth: 300}}}}
    renderOption={({key, ...props}, place) => (
      <Box component="li" key={key} {...props} sx={{flexDirection: 'column', alignItems: 'flex-start !important'}}>
        <Typography sx={{fontWeight: 600}}>{place.primary}</Typography>
        <Typography variant="caption" color="text.secondary">
          {place.secondary}
        </Typography>
      </Box>
    )}
    renderInput={params => (
      <TextField
        {...params}
        size="small"
        placeholder="Room number or place"
        autoFocus={autoFocus}
        slotProps={{
          ...params.slotProps,
          input: {
            ...params.slotProps.input,
            startAdornment: (
              <InputAdornment position="start" sx={{color: 'inherit'}}>
                <SearchIcon />
              </InputAdornment>
            ),
          },
          htmlInput: {...params.slotProps.htmlInput, 'aria-label': 'Search for a room or place'},
        }}
        sx={{
          '& .MuiOutlinedInput-root': {
            color: 'white',
            bgcolor: 'rgba(255, 255, 255, 0.15)',
            borderRadius: 6,
            '& fieldset': {border: 'none'},
            '&.Mui-focused': {bgcolor: 'rgba(255, 255, 255, 0.25)'},
          },
          '& .MuiAutocomplete-clearIndicator, & .MuiAutocomplete-popupIndicator': {color: 'white'},
          '& input::placeholder': {color: 'white', opacity: 0.7},
        }}
      />
    )}
  />
);
