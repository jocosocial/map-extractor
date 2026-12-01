import CloseIcon from '@mui/icons-material/Close';
import KingBedIcon from '@mui/icons-material/KingBed';
import SearchIcon from '@mui/icons-material/Search';
import ZoomInIcon from '@mui/icons-material/ZoomIn';
import ZoomOutIcon from '@mui/icons-material/ZoomOut';
import Badge from '@mui/material/Badge';
import Box from '@mui/material/Box';
import Button from '@mui/material/Button';
import Chip from '@mui/material/Chip';
import CircularProgress from '@mui/material/CircularProgress';
import Fab from '@mui/material/Fab';
import FormControlLabel from '@mui/material/FormControlLabel';
import IconButton from '@mui/material/IconButton';
import {useTheme} from '@mui/material/styles';
import Switch from '@mui/material/Switch';
import Tab from '@mui/material/Tab';
import Tabs from '@mui/material/Tabs';
import Tooltip from '@mui/material/Tooltip';
import Typography from '@mui/material/Typography';
import useMediaQuery from '@mui/material/useMediaQuery';
import {
  Suspense,
  use,
  useEffect,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
  type PointerEvent as ReactPointerEvent,
} from 'react';

import {categoryGroupsFor, findCategory, fullyAftCodes, maxGuests, voyageFor} from '../categories';
import {CategoryPicker, formatPrice, guestsLabel, pricePerPerson} from '../CategoryPicker';
import {clustersFor, highlightColor, type Cluster} from '../clusters';
import {DeckImage} from '../DeckImage';
import {Header} from '../Header';
import {buildPlaces, LocationSearch, type Place} from '../LocationSearch';
import {loadShip, type Deck, type Rect, type Ship, type ShipSummary} from '../ships';
import {useDeckZoom} from '../useDeckZoom';
import {replaceRoute} from '../useHashRoute';
import {usePersistentState} from '../usePersistentState';

const shipRequests = new Map<string, Promise<Ship>>();
const requestShip = (id: string) => {
  if (!shipRequests.has(id)) shipRequests.set(id, loadShip(id)!);
  return shipRequests.get(id)!;
};

interface ShipScreenProps {
  summary: ShipSummary;
  categories: string[];
}

export const ShipScreen = ({summary, categories}: ShipScreenProps) => {
  const [cabinDecksOnly, setCabinDecksOnly] = usePersistentState('deckMaps.cabinDecksOnly', false);

  return (
    <Box sx={{display: 'flex', flexDirection: 'column', height: '100svh', overflow: 'hidden'}}>
      <Suspense
        fallback={
          <>
            <Header title={summary.name} backHref="#/" />
            <Box sx={{flexGrow: 1, display: 'grid', placeItems: 'center'}}>
              <CircularProgress aria-label="Loading deck plans" />
            </Box>
          </>
        }>
        <ShipBrowser
          summary={summary}
          categories={categories}
          cabinDecksOnly={cabinDecksOnly}
          onCabinDecksOnlyChange={setCabinDecksOnly}
        />
      </Suspense>
    </Box>
  );
};

const CabinDecksSwitch = ({checked, onChange}: {checked: boolean; onChange: (checked: boolean) => void}) => (
  <FormControlLabel
    control={
      <Switch
        checked={checked}
        onChange={e => onChange(e.target.checked)}
        slotProps={{input: {'aria-label': 'Cabin decks only'}}}
        sx={{
          '& .MuiSwitch-switchBase.Mui-checked': {color: 'white'},
          '& .MuiSwitch-switchBase.Mui-checked + .MuiSwitch-track': {bgcolor: 'white', opacity: 0.5},
        }}
      />
    }
    label={
      <Typography variant="body2" sx={{display: {xs: 'none', md: 'block'}, fontWeight: 600, whiteSpace: 'nowrap'}}>
        Cabin decks only
      </Typography>
    }
    sx={{mr: 0, flexShrink: 0}}
  />
);

/** A deck to draw, or a run of hidden decks drawn as a break in the sequence. */
type DeckItem = {kind: 'deck'; deck: Deck; index: number} | {kind: 'gap'; decks: Deck[]};

const hasCabins = (deck: Deck) => deck.labels.some(label => label.kind === 'cabin');

/** `keepIndex` is a deck to show even without cabins: the one holding a searched-for place. */
const deckItems = (ship: Ship, cabinDecksOnly: boolean, keepIndex?: number): DeckItem[] => {
  const items: DeckItem[] = [];
  ship.decks.forEach((deck, index) => {
    if (!cabinDecksOnly || hasCabins(deck) || index === keepIndex) {
      items.push({kind: 'deck', deck, index});
      return;
    }
    const last = items.at(-1);
    if (last?.kind === 'gap') last.decks.push(deck);
    else items.push({kind: 'gap', decks: [deck]});
  });
  return items;
};

const gapNumbers = (decks: Deck[]) =>
  decks.length === 1 ? `${decks[0].number}` : `${decks[0].number}–${decks.at(-1)!.number}`;
const gapDescription = (decks: Deck[]) =>
  `${decks.length === 1 ? 'Deck' : 'Decks'} ${gapNumbers(decks)} hidden: no cabins`;

/**
 * What to bring into view: the first element matching `selector` (a category's blocks, or the
 * search marker). `seq` changes each time, so asking for the same thing again scrolls again.
 */
interface ScrollTarget {
  selector: string;
  seq: number;
}

const clusterSelector = (code: string) => `[data-cluster="${CSS.escape(code)}"]`;
const MARKER_SELECTOR = '[data-marker]';

/** A searched-for place, drawn on its deck. */
interface Marker {
  deckIndex: number;
  rect: Rect;
}

interface DeckViewProps {
  ship: Ship;
  shipId: string;
  items: DeckItem[];
  /** Per deck, indexed like ship.decks; undefined when no category is picked. */
  clusters?: Cluster[][];
  marker?: Marker;
  scrollTarget?: ScrollTarget;
}

const cabinCount = (clusters: Cluster[] | undefined) => clusters?.reduce((n, c) => n + c.cabins.length, 0) ?? 0;

interface ShipBrowserProps {
  summary: ShipSummary;
  categories: string[];
  cabinDecksOnly: boolean;
  onCabinDecksOnlyChange: (value: boolean) => void;
}

const ShipBrowser = ({summary, categories, cabinDecksOnly, onCabinDecksOnlyChange}: ShipBrowserProps) => {
  const shipId = summary.id;
  const ship = use(requestShip(shipId));
  const theme = useTheme();
  const isWide = useMediaQuery(theme.breakpoints.up('sm'), {noSsr: true});
  const [pickerOpen, setPickerOpen] = useState(false);

  const groups = useMemo(() => categoryGroupsFor(ship, shipId), [ship, shipId]);
  // Picked categories this ship actually has, in pick order. Keyed by a string so a re-parsed
  // but unchanged URL doesn't recompute everything downstream.
  const pickedKey = categories.filter(code => findCategory(groups, code)).join(',');
  const picked = useMemo(() => (pickedKey ? pickedKey.split(',') : []), [pickedKey]);
  const clusters = useMemo(
    () =>
      picked.length
        ? ship.decks.map(deck => picked.flatMap((code, k) => clustersFor(ship, deck, code, highlightColor(k))))
        : undefined,
    [ship, picked],
  );
  const colorOf = (code: string) => {
    const k = picked.indexOf(code);
    return k < 0 ? undefined : highlightColor(k);
  };

  const voyage = voyageFor(shipId);
  const [preferredGuests, setGuests] = usePersistentState('deckMaps.guests', 2);
  // A ship whose cabins take at most four guests can't show five-guest pricing.
  const guests = Math.min(preferredGuests, Math.max(1, maxGuests(groups)));
  const pickedInfo = useMemo(
    () =>
      picked.map(code => {
        const {group, category} = findCategory(groups, code)!;
        const price = category.soldOut ? undefined : pricePerPerson(category, guests);
        return {code, group, category, price};
      }),
    [groups, picked, guests],
  );
  const places = useMemo(() => buildPlaces(ship), [ship]);
  const aftCodes = useMemo(() => fullyAftCodes(ship), [ship]);
  const [place, setPlace] = useState<Place | null>(null);
  const [searchOpen, setSearchOpen] = useState(false); // phones: the search box takes over the bar
  const marker = useMemo(() => (place ? {deckIndex: place.deckIndex, rect: place.label} : undefined), [place]);
  const items = useMemo(() => deckItems(ship, cabinDecksOnly, place?.deckIndex), [ship, cabinDecksOnly, place]);

  // Opening a link scrolls to its last-picked category, and choosing a search result scrolls to
  // it. Picking or clearing categories leaves the view where it is.
  const [scrollTarget, setScrollTarget] = useState<ScrollTarget | undefined>(() =>
    picked.length ? {selector: clusterSelector(picked.at(-1)!), seq: 0} : undefined,
  );
  const scrollTo = (selector: string) => setScrollTarget(target => ({selector, seq: (target?.seq ?? 0) + 1}));

  const choosePlace = (next: Place | null) => {
    setPlace(next);
    if (next) {
      scrollTo(MARKER_SELECTOR);
      setSearchOpen(false);
    }
  };

  const toggle = (code: string) =>
    replaceRoute({shipId, categories: picked.includes(code) ? picked.filter(c => c !== code) : [...picked, code]});
  const selectMany = (codes: string[]) => replaceRoute({shipId, categories: codes});
  const clearCategories = () => replaceRoute({shipId, categories: []});
  const clearAll = () => {
    clearCategories();
    setPlace(null);
  };

  const decksWithMatches = clusters
    ? ship.decks.filter((_, i) => clusters[i].length).map(deck => deck.number)
    : [];
  const blocks = clusters?.reduce((n, c) => n + c.length, 0) ?? 0;
  const cabins = pickedInfo.reduce((n, p) => n + p.category.cabinCount, 0);
  const single = pickedInfo.length === 1 ? pickedInfo[0] : undefined;

  const search = (
    <LocationSearch places={places} value={place} onChange={choosePlace} autoFocus={!isWide && searchOpen} />
  );

  return (
    <>
      {isWide ? (
        <Header title={summary.name} backHref="#/">
          {search}
          <CabinDecksSwitch checked={cabinDecksOnly} onChange={onCabinDecksOnlyChange} />
        </Header>
      ) : searchOpen ? (
        <Header>
          {search}
          <IconButton onClick={() => setSearchOpen(false)} color="inherit" edge="end" aria-label="Close search">
            <CloseIcon />
          </IconButton>
        </Header>
      ) : (
        <Header title={summary.name} backHref="#/">
          <IconButton onClick={() => setSearchOpen(true)} color="inherit" aria-label="Search for a room or place">
            <SearchIcon />
          </IconButton>
          <CabinDecksSwitch checked={cabinDecksOnly} onChange={onCabinDecksOnlyChange} />
        </Header>
      )}
      {/*
        Always shown and always the same height, so picking or clearing never resizes or shifts
        the decks below. Chips scroll sideways rather than wrapping onto more lines.
      */}
      <Box
        sx={{
          height: {xs: 80, sm: 56},
          flexShrink: 0,
          px: 2,
          bgcolor: 'background.paper',
          borderBottom: 1,
          borderColor: 'divider',
          display: 'flex',
          alignItems: 'center',
          gap: 1,
        }}>
        <Box
          role="status"
          sx={{
            flexGrow: 1,
            minWidth: 0,
            display: 'flex',
            flexDirection: {xs: 'column', sm: 'row'},
            alignItems: {xs: 'stretch', sm: 'center'},
            gap: {xs: 0.5, sm: 1.5},
          }}>
          {(place || pickedInfo.length > 0) && (
            <Box
              sx={{
                display: 'flex',
                gap: 1,
                overflowX: 'auto',
                flex: '0 1 auto',
                minWidth: 0,
                scrollbarWidth: 'none',
                '&::-webkit-scrollbar': {display: 'none'},
                '& > *': {flexShrink: 0},
              }}>
              {place && (
                <Chip
                  label={place.primary}
                  title={`${place.secondary}. Click to show it again.`}
                  onClick={() => scrollTo(MARKER_SELECTOR)}
                  onDelete={() => setPlace(null)}
                  sx={{
                    bgcolor: 'rgb(229, 57, 53)',
                    color: 'white',
                    fontWeight: 600,
                    // Clicking scrolls back to the place; keep the marker red through hover and focus.
                    '&:hover, &.Mui-focusVisible': {bgcolor: 'rgb(198, 40, 40)'},
                    '& .MuiChip-deleteIcon': {color: 'rgba(255, 255, 255, 0.75)', '&:hover': {color: 'white'}},
                  }}
                />
              )}
              {pickedInfo.map(({code, group, category, price}) => (
                <Chip
                  key={code}
                  label={
                    single
                      ? group.named
                        ? `${code} · ${group.name}`
                        : code
                      : [code, category.soldOut ? 'sold out' : price !== undefined && formatPrice(price)]
                          .filter(Boolean)
                          .join(' · ')
                  }
                  onDelete={() => toggle(code)}
                  sx={{
                    bgcolor: colorOf(code),
                    color: 'white',
                    fontWeight: 600,
                    '& .MuiChip-deleteIcon': {color: 'rgba(255, 255, 255, 0.75)', '&:hover': {color: 'white'}},
                  }}
                />
              ))}
            </Box>
          )}
          <Typography
            variant="body2"
            color="text.secondary"
            noWrap
            // Stacked under the chips on phones; beside them, taking the rest of the line, on wider screens.
            sx={{flex: {xs: 'none', sm: '1 1 0'}, minWidth: 0}}>
            {pickedInfo.length > 0 ? (
              <>
                {cabins} cabins in {blocks} {blocks === 1 ? 'block' : 'blocks'} on{' '}
                {decksWithMatches.length === 1 ? 'deck' : 'decks'} {decksWithMatches.join(', ')}
                {single?.category.soldOut && ' · sold out'}
                {single?.price !== undefined && ` · ${formatPrice(single.price)} pp for ${guestsLabel(guests)}`}
                {!single && voyage && ` · prices pp for ${guestsLabel(guests)}`}
              </>
            ) : place ? (
              place.secondary
            ) : (
              'Pick cabin categories, or search for a room or place.'
            )}
          </Typography>
        </Box>
        <Button
          onClick={clearAll}
          startIcon={<CloseIcon />}
          // Hidden rather than removed, so the chips' width doesn't change either.
          sx={{
            minHeight: 36,
            px: 1.5,
            flexShrink: 0,
            visibility: place || pickedInfo.length > 0 ? 'visible' : 'hidden',
          }}>
          Clear
        </Button>
      </Box>
      {isWide ? (
        <DeckStrip
          ship={ship}
          shipId={shipId}
          items={items}
          clusters={clusters}
          marker={marker}
          scrollTarget={scrollTarget}
        />
      ) : (
        <DeckCarousel
          ship={ship}
          shipId={shipId}
          items={items}
          clusters={clusters}
          marker={marker}
          scrollTarget={scrollTarget}
        />
      )}
      <Fab
        variant="extended"
        color="primary"
        onClick={() => setPickerOpen(true)}
        aria-haspopup="dialog"
        sx={{position: 'fixed', right: 16, bottom: 'calc(16px + env(safe-area-inset-bottom))'}}>
        <KingBedIcon sx={{mr: 1}} />
        {picked.length === 0
          ? 'Cabin categories'
          : picked.length === 1
            ? `Category ${picked[0]}`
            : `${picked.length} categories`}
      </Fab>
      <CategoryPicker
        open={pickerOpen}
        onClose={() => setPickerOpen(false)}
        groups={groups}
        selected={picked}
        onToggle={toggle}
        onSelectMany={selectMany}
        aftCodes={aftCodes}
        onClear={clearCategories}
        colorOf={colorOf}
        subtitle={voyage && `JoCo Cruise ${voyage.voyage} pricing · ${voyage.dates}`}
        guests={guests}
        onGuestsChange={setGuests}
        anchor={isWide ? 'right' : 'bottom'}
      />
    </>
  );
};

const DECK_HEADING_PX = 56;

const ZoomControls = ({zoom, zoomIn, zoomOut, canZoomIn, canZoomOut}: ReturnType<typeof useDeckZoom>) => (
  <Box
    sx={{
      position: 'absolute',
      left: 16,
      bottom: 'calc(16px + env(safe-area-inset-bottom))',
      display: 'flex',
      alignItems: 'center',
      bgcolor: 'background.paper',
      borderRadius: 6,
      boxShadow: 3,
      px: 0.5,
    }}>
    <IconButton onClick={zoomOut} disabled={!canZoomOut} aria-label="Zoom out">
      <ZoomOutIcon />
    </IconButton>
    <Typography variant="body2" sx={{minWidth: 40, textAlign: 'center', fontVariantNumeric: 'tabular-nums'}}>
      {Number(zoom.toFixed(1))}×
    </Typography>
    <IconButton onClick={zoomIn} disabled={!canZoomIn} aria-label="Zoom in">
      <ZoomInIcon />
    </IconButton>
  </Box>
);

/** Tablets and wider: every deck side by side, fitted to the screen height, then zoomable. */
const DeckStrip = ({ship, shipId, items, clusters, marker, scrollTarget}: DeckViewProps) => {
  const scrollerRef = useRef<HTMLDivElement>(null);
  const [viewportHeight, setViewportHeight] = useState(0);
  const zoomState = useDeckZoom(scrollerRef, () => scrollerRef.current);
  const {zoom} = zoomState;
  const drag = useRef<{x: number; y: number; left: number; top: number} | null>(null);

  useLayoutEffect(() => {
    const el = scrollerRef.current!;
    const observer = new ResizeObserver(() => setViewportHeight(el.clientHeight));
    observer.observe(el);
    return () => observer.disconnect();
  }, []);

  // Mouse users get drag-to-pan; touch and pens already scroll natively.
  const onPointerDown = (e: ReactPointerEvent) => {
    if (e.pointerType !== 'mouse' || e.button !== 0) return;
    const el = scrollerRef.current!;
    drag.current = {x: e.clientX, y: e.clientY, left: el.scrollLeft, top: el.scrollTop};
    el.setPointerCapture(e.pointerId);
  };
  const onPointerMove = (e: ReactPointerEvent) => {
    if (!drag.current) return;
    const el = scrollerRef.current!;
    el.scrollLeft = drag.current.left - (e.clientX - drag.current.x);
    el.scrollTop = drag.current.top - (e.clientY - drag.current.y);
  };
  const endDrag = () => (drag.current = null);

  // Bring the first block of a newly picked category into view.
  const ready = viewportHeight > 0;
  useEffect(() => {
    if (!scrollTarget || !ready) return;
    scrollerRef.current!.querySelector(scrollTarget.selector)?.scrollIntoView({
      behavior: 'smooth',
      block: 'center',
      inline: 'center',
    });
  }, [scrollTarget, ready]);

  const imageHeight = Math.max(0, viewportHeight - DECK_HEADING_PX - 32) * zoom;
  const imageWidth = (imageHeight * ship.geometry.imagePx.w) / ship.geometry.imagePx.h;

  return (
    <Box sx={{position: 'relative', flexGrow: 1, minHeight: 0}}>
      <Box
        ref={scrollerRef}
        onPointerDown={onPointerDown}
        onPointerMove={onPointerMove}
        onPointerUp={endDrag}
        onPointerCancel={endDrag}
        sx={{
          height: '100%',
          overflow: 'auto',
          display: 'flex',
          gap: {sm: 2, md: 3},
          px: 3,
          py: 2,
          cursor: 'grab',
          '&:active': {cursor: 'grabbing'},
          // Pinching here zooms the decks (useDeckZoom), not the page.
          touchAction: 'pan-x pan-y',
        }}>
        {viewportHeight > 0 &&
          items.map(item => {
            if (item.kind === 'gap') {
              return (
                <Tooltip key={`gap-${item.decks[0].number}`} title={gapDescription(item.decks)}>
                  <Box
                    role="separator"
                    aria-label={gapDescription(item.decks)}
                    sx={{flexShrink: 0, width: 32, display: 'flex', flexDirection: 'column', alignItems: 'center'}}>
                    <Box sx={{height: DECK_HEADING_PX, display: 'flex', alignItems: 'center'}}>
                      <Typography variant="caption" color="text.secondary" sx={{whiteSpace: 'nowrap'}}>
                        {gapNumbers(item.decks)}
                      </Typography>
                    </Box>
                    <Box sx={{height: imageHeight, borderLeft: '2px dashed', borderColor: 'text.secondary', opacity: 0.5}} />
                  </Box>
                </Tooltip>
              );
            }
            const {deck, index: i} = item;
            const count = cabinCount(clusters?.[i]);
            return (
              <Box key={deck.number} component="section" aria-label={`Deck ${deck.number}`} sx={{flexShrink: 0}}>
                <Box sx={{height: DECK_HEADING_PX, display: 'flex', flexDirection: 'column', justifyContent: 'center'}}>
                  <Typography component="h2" sx={{fontWeight: 700, lineHeight: 1.2, whiteSpace: 'nowrap'}}>
                    Deck {deck.number}
                    {count > 0 && (
                      <Typography component="span" color="primary" sx={{fontWeight: 700}}>
                        {' '}
                        · {count}
                      </Typography>
                    )}
                  </Typography>
                  <Typography variant="caption" color="text.secondary" noWrap sx={{maxWidth: Math.max(imageWidth, 96)}}>
                    {deck.name}
                  </Typography>
                </Box>
                <DeckImage
                  ship={ship}
                  shipId={shipId}
                  deck={deck}
                  clusters={clusters?.[i]}
                  marker={marker?.deckIndex === i ? marker.rect : undefined}
                  height={imageHeight}
                />
              </Box>
            );
          })}
      </Box>
      <ZoomControls {...zoomState} />
    </Box>
  );
};

/** Phones: one deck per screen at full width, scrolled vertically; swipe sideways between decks. */
const DeckCarousel = ({ship, shipId, items, clusters, marker, scrollTarget}: DeckViewProps) => {
  const scrollerRef = useRef<HTMLDivElement>(null);
  const [index, setIndex] = useState(0);
  // Zooming widens the current deck's slide, which then scrolls both ways.
  const zoomState = useDeckZoom(scrollerRef, () => scrollerRef.current?.children[index] as HTMLElement | undefined);


  const goTo = (i: number) => {
    const el = scrollerRef.current!;
    el.scrollTo({left: i * el.clientWidth, behavior: 'smooth'});
  };

  // Slides are only the shown decks; hidden ones appear as a mark in the tab bar.
  const slides = items.flatMap(item => (item.kind === 'deck' ? [item] : []));
  const currentDeck = useRef<number | undefined>(undefined);

  const onScroll = () => {
    const el = scrollerRef.current!;
    const i = Math.round(el.scrollLeft / el.clientWidth);
    setIndex(i);
    currentDeck.current = slides[i]?.deck.number;
  };

  // When something is picked or searched for, swipe to its deck and scroll down to it.
  // Done by hand rather than scrollIntoView, which doesn't respect the carousel's snap points.
  useEffect(() => {
    if (!scrollTarget) return;
    const slideEls = [...scrollerRef.current!.children] as HTMLElement[];
    const i = slideEls.findIndex(el => el.querySelector(scrollTarget.selector));
    if (i < 0) return;
    goTo(i);
    const slide = slideEls[i];
    const target = slide.querySelector(scrollTarget.selector);
    if (!target) return;
    const top = target.getBoundingClientRect().top - slide.getBoundingClientRect().top + slide.scrollTop;
    slide.scrollTo({top: Math.max(0, top - slide.clientHeight / 3), behavior: 'smooth'});
  }, [scrollTarget]);

  // Stay on the same deck when decks are hidden or shown.
  useLayoutEffect(() => {
    const el = scrollerRef.current!;
    const i = Math.max(0, slides.findIndex(slide => slide.deck.number === currentDeck.current));
    el.scrollLeft = i * el.clientWidth;
    setIndex(i);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [items]);

  return (
    <>
      <Tabs
        value={Math.min(index, slides.length - 1)}
        onChange={(_, i: number) => goTo(i)}
        variant="scrollable"
        scrollButtons={false}
        aria-label="Decks"
        sx={{borderBottom: 1, borderColor: 'divider', bgcolor: 'background.paper', minHeight: 48, flexShrink: 0}}>
        {items.map(item => {
          if (item.kind === 'gap') {
            return (
              <Tab
                key={`gap-${item.decks[0].number}`}
                value={`gap-${item.decks[0].number}`}
                disabled
                aria-label={gapDescription(item.decks)}
                label={<Box sx={{width: 0, height: 24, borderLeft: '2px dashed', borderColor: 'text.secondary', opacity: 0.5}} />}
                sx={{minWidth: 0, px: 0.5}}
              />
            );
          }
          const {deck, index: i} = item;
          const count = cabinCount(clusters?.[i]);
          return (
            <Tab
              key={deck.number}
              value={slides.indexOf(item)}
              label={
                <Badge badgeContent={count} color="primary" max={999} sx={{'& .MuiBadge-badge': {right: -10}}}>
                  Deck {deck.number}
                </Badge>
              }
              sx={{minWidth: 0, px: 2.5}}
            />
          );
        })}
      </Tabs>
      <Box sx={{position: 'relative', flexGrow: 1, minHeight: 0, display: 'flex'}}>
        <Box
          ref={scrollerRef}
          onScroll={onScroll}
          sx={{
            flexGrow: 1,
            minWidth: 0,
            display: 'flex',
            overflowX: 'auto',
            overflowY: 'hidden',
            scrollSnapType: 'x mandatory',
            overscrollBehaviorX: 'contain',
            scrollbarWidth: 'none',
            '&::-webkit-scrollbar': {display: 'none'},
            // Pinching here zooms the deck (useDeckZoom), not the page.
            touchAction: 'pan-x pan-y',
          }}>
          {slides.map(({deck, index: i}) => (
            <Box
              key={deck.number}
              component="section"
              aria-label={`Deck ${deck.number}`}
              sx={{
                flex: '0 0 100%',
                height: '100%',
                overflow: 'auto', // both ways once zoomed in
                scrollSnapAlign: 'start',
                scrollSnapStop: 'always',
                px: 2,
                pt: 2,
                pb: 12,
              }}>
              <Typography
                component="h2"
                sx={{fontWeight: 700, mb: 1.5, position: 'sticky', left: 0, width: 'max-content'}}>
                Deck {deck.number} · {deck.name}
              </Typography>
              <DeckImage
                ship={ship}
                shipId={shipId}
                deck={deck}
                clusters={clusters?.[i]}
                marker={marker?.deckIndex === i ? marker.rect : undefined}
                width={`${zoomState.zoom * 100}%`}
              />
            </Box>
          ))}
        </Box>
        <ZoomControls {...zoomState} />
      </Box>
    </>
  );
};
