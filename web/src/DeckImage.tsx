import Box from '@mui/material/Box';
import {useId} from 'react';

import type {Cluster} from './clusters';
import {deckImageUrl, type Deck, type Rect, type Ship} from './ships';

// Extra room around a searched-for label, in image pixels, so the outline frames the room rather
// than hugging the text.
const MARKER_PAD = {x: 14, y: 12};
const MARKER_COLOR = 'rgb(229, 57, 53)';

interface DeckImageProps {
  ship: Ship;
  shipId: string;
  deck: Deck;
  /** Undefined when no category is picked; an empty list dims the whole deck. */
  clusters?: Cluster[];
  /** A searched-for spot to mark, in fractions of the image. */
  marker?: Rect;
  /** Set one; the other follows from the image's aspect ratio. */
  width?: number | string;
  height?: number | string;
}

export const DeckImage = ({ship, shipId, deck, clusters, marker, width, height}: DeckImageProps) => {
  // useId's output isn't a valid url(#...) fragment as-is.
  const maskId = `deck-mask-${useId().replace(/[^\w-]/g, '')}`;
  const {w, h} = ship.geometry.imagePx;
  const src = deckImageUrl(shipId, deck);
  const blocks = clusters?.flatMap(c => c.blocks) ?? [];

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
              <rect key={i} x={b.x} y={b.y} width={b.w} height={b.h} fill="black" />
            ))}
          </mask>
          <rect width={w} height={h} fill="rgb(10, 20, 28)" opacity={0.55} mask={`url(#${maskId})`} />
          {clusters.map((cluster, i) => (
            <g key={i} data-cluster={cluster.code}>
              {cluster.blocks.map((b, j) => (
                <rect
                  key={j}
                  x={b.x}
                  y={b.y}
                  width={b.w}
                  height={b.h}
                  fill="none"
                  stroke="white"
                  strokeWidth={6}
                  vectorEffect="non-scaling-stroke"
                />
              ))}
              {cluster.blocks.map((b, j) => (
                <rect
                  key={j}
                  x={b.x}
                  y={b.y}
                  width={b.w}
                  height={b.h}
                  fill="none"
                  stroke={cluster.color}
                  strokeWidth={3}
                  vectorEffect="non-scaling-stroke"
                />
              ))}
            </g>
          ))}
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
                x={marker.x * w - MARKER_PAD.x}
                y={marker.y * h - MARKER_PAD.y}
                width={marker.w * w + 2 * MARKER_PAD.x}
                height={marker.h * h + 2 * MARKER_PAD.y}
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
    </Box>
  );
};
