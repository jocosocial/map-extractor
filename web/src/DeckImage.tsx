import Box from '@mui/material/Box';
import {useId, useMemo, type PointerEvent as ReactPointerEvent} from 'react';

import {outlinePath, TOUCH_PT, type Cluster} from './clusters';
import {roomBoxes} from './rooms';
import {cabinId, deckImageUrl, type Deck, type Label, type Rect, type Ship} from './ships';

// Extra room around a searched-for label, in image pixels, so the outline frames the room rather
// than hugging the text.
const MARKER_PAD = {x: 14, y: 12};
const MARKER_COLOR = 'rgb(229, 57, 53)';

interface DeckImageProps {
  ship: Ship;
  shipId: string;
  deck: Deck;
  /**
   * Undefined when nothing is picked or searched for; otherwise the deck dims except for these
   * and the marker, and an empty list with no marker dims the whole deck.
   */
  clusters?: Cluster[];
  /** A searched-for spot to mark, in fractions of the image. */
  marker?: Rect;
  /** The room whose details are showing, outlined. */
  activeRoom?: Label;
  /** A mouse moving onto or off a room (null). Touch and pens only click. */
  onRoomHover?: (label: Label | null, target: Element | null) => void;
  onRoomClick?: (label: Label, target: Element) => void;
  /** Set one; the other follows from the image's aspect ratio. */
  width?: number | string;
  height?: number | string;
}

export const DeckImage = ({
  ship,
  shipId,
  deck,
  clusters,
  marker,
  activeRoom,
  onRoomHover,
  onRoomClick,
  width,
  height,
}: DeckImageProps) => {
  // useId's output isn't a valid url(#...) fragment as-is.
  const maskId = `deck-mask-${useId().replace(/[^\w-]/g, '')}`;
  const {w, h} = ship.geometry.imagePx;
  const src = deckImageUrl(shipId, deck);
  // Neighbouring fills are drawn with a hairline-to-wall gap between them; growing each box by
  // half the widest such gap closes the seams, both in the dimming and in the outlines.
  const snap = (TOUCH_PT / 2) * ship.geometry.zoom;
  const blocks = clusters?.flatMap(c => c.blocks) ?? [];
  // The marker's outline, in image pixels; also the hole it leaves in the dimming.
  const markerBox = marker && {
    x: marker.x * w - MARKER_PAD.x,
    y: marker.y * h - MARKER_PAD.y,
    w: marker.w * w + 2 * MARKER_PAD.x,
    h: marker.h * h + 2 * MARKER_PAD.y,
  };
  const rooms = useMemo(() => roomBoxes(deck), [deck]);
  const activeBox = activeRoom && rooms.get(activeRoom);
  const isMouse = (e: ReactPointerEvent) => e.pointerType === 'mouse';

  return (
    <Box sx={{position: 'relative', aspectRatio: `${w} / ${h}`, flexShrink: 0, width, height}}>
      <Box
        component="img"
        src={src}
        alt={`Deck ${deck.number}, ${deck.name}`}
        draggable={false}
        sx={{display: 'block', width: '100%', height: '100%', userSelect: 'none'}}
      />
      {clusters && (
        <Box
          component="svg"
          viewBox={`0 0 ${w} ${h}`}
          aria-hidden
          sx={{
            position: 'absolute',
            inset: 0,
            width: '100%',
            height: '100%',
            pointerEvents: 'none',
            // Clip to the hull, using the deck image's own alpha, so only the ship dims.
            maskImage: `url("${src}")`,
            maskSize: '100% 100%',
            WebkitMaskImage: `url("${src}")`,
            WebkitMaskSize: '100% 100%',
          }}>
          <mask id={maskId}>
            <rect width={w} height={h} fill="white" />
            {blocks.map((b, i) => (
              <rect key={i} x={b.x - snap} y={b.y - snap} width={b.w + 2 * snap} height={b.h + 2 * snap} fill="black" />
            ))}
            {markerBox && (
              <rect x={markerBox.x} y={markerBox.y} width={markerBox.w} height={markerBox.h} rx={10} fill="black" />
            )}
          </mask>
          <rect width={w} height={h} fill="rgb(10, 20, 28)" opacity={0.55} mask={`url(#${maskId})`} />
          {clusters.map((cluster, i) => {
            // One outline around the whole cluster, not one per block or room inside it.
            const d = outlinePath(cluster.blocks, snap);
            return (
              <g key={i} data-cluster={cluster.code}>
                {[
                  {stroke: 'white', width: 6},
                  {stroke: cluster.color, width: 3},
                ].map(({stroke, width: strokeWidth}) => (
                  <path
                    key={stroke}
                    d={d}
                    fill="none"
                    stroke={stroke}
                    strokeWidth={strokeWidth}
                    strokeLinecap="square"
                    vectorEffect="non-scaling-stroke"
                  />
                ))}
              </g>
            );
          })}
        </Box>
      )}
      {marker && (
        <Box
          component="svg"
          viewBox={`0 0 ${w} ${h}`}
          aria-hidden
          sx={{
            position: 'absolute',
            inset: 0,
            width: '100%',
            height: '100%',
            pointerEvents: 'none',
            overflow: 'visible',
            '@keyframes deckMarkerPulse': {'0%, 100%': {strokeOpacity: 1}, '50%': {strokeOpacity: 0.35}},
          }}>
          <g data-marker>
            {[
              {stroke: 'white', width: 9},
              {stroke: MARKER_COLOR, width: 5},
            ].map(({stroke, width: strokeWidth}) => (
              <Box
                key={stroke}
                component="rect"
                x={markerBox!.x}
                y={markerBox!.y}
                width={markerBox!.w}
                height={markerBox!.h}
                rx={10}
                fill="none"
                stroke={stroke}
                strokeWidth={strokeWidth}
                vectorEffect="non-scaling-stroke"
                sx={{animation: 'deckMarkerPulse 1.2s ease-in-out infinite'}}
              />
            ))}
          </g>
        </Box>
      )}
      {onRoomClick && (
        // Every stateroom as something to point at or tap. Transparent; only the room showing
        // its details is outlined.
        <Box
          component="svg"
          viewBox={`0 0 ${w} ${h}`}
          sx={{position: 'absolute', inset: 0, width: '100%', height: '100%', pointerEvents: 'none'}}>
          {[...rooms].map(([label, box]) => (
            <Box
              component="rect"
              key={`${label.x},${label.y}`}
              data-room={cabinId(label)}
              x={box.x * w}
              y={box.y * h}
              width={box.w * w}
              height={box.h * h}
              fill="transparent"
              aria-label={`Stateroom ${cabinId(label)}`}
              onPointerEnter={(e: ReactPointerEvent<SVGRectElement>) => isMouse(e) && onRoomHover?.(label, e.currentTarget)}
              onPointerLeave={(e: ReactPointerEvent<SVGRectElement>) => isMouse(e) && onRoomHover?.(null, null)}
              onClick={e => onRoomClick(label, e.currentTarget)}
              sx={{pointerEvents: 'all', cursor: 'pointer'}}
            />
          ))}
          {activeBox &&
            [
              {stroke: 'white', width: 6},
              {stroke: 'rgb(6, 57, 83)', width: 3},
            ].map(({stroke, width: strokeWidth}) => (
              <rect
                key={stroke}
                x={activeBox.x * w}
                y={activeBox.y * h}
                width={activeBox.w * w}
                height={activeBox.h * h}
                fill="none"
                stroke={stroke}
                strokeWidth={strokeWidth}
                vectorEffect="non-scaling-stroke"
                pointerEvents="none"
              />
            ))}
        </Box>
      )}
    </Box>
  );
};
