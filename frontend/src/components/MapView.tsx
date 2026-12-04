import { Circle, CircleMarker, MapContainer, Polygon, TileLayer, Tooltip } from 'react-leaflet'
import type { LatLngExpression } from 'leaflet'
import { useMapData } from '@/api/hooks'
import type { Band } from '@/api/types'
import { ErrorNote } from '@/components/bits'
import { Skeleton } from '@/components/ui/skeleton'
import { assessmentLabel } from '@/lib/labels'

// Leaflet needs literal colours. These match the status tokens in index.css.
const BAND_COLOUR: Record<Band, string> = { high: '#1f7a4d', medium: '#9a6a00', low: '#b3261e' }
const QUIET = '#4b6785'

export function MapView({ selected, onSelect }: { selected?: string; onSelect: (dmaId: string) => void }) {
  const { data, isLoading, error, refetch } = useMapData(true)
  if (isLoading) return <Skeleton className="h-[28rem] w-full" />
  if (error || !data) return <ErrorNote error={error} retry={refetch} />

  return (
    <div className="overflow-hidden rounded-lg border bg-card">
      <MapContainer
        bounds={data.dmas.map((dma) => dma.centroid)}
        boundsOptions={{ padding: [24, 24] }}
        scrollWheelZoom
        className="h-[28rem] w-full"
      >
        {/* If tiles cannot load (no internet), the shapes below still draw on a plain background. */}
        <TileLayer
          url="https://tile.openstreetmap.org/{z}/{x}/{y}.png"
          attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'
        />
        {data.dmas.map((dma) => {
          const active = dma.assessment && dma.assessment !== 'normal'
          const colour = active && dma.confidence_band ? BAND_COLOUR[dma.confidence_band] : QUIET
          const style = {
            color: colour,
            weight: dma.dma_id === selected ? 4 : 2,
            fillOpacity: active ? 0.3 : 0.12,
            // Dashed outline: this boundary is not in the data pack, only the centre point is.
            dashArray: dma.approximate ? '6 6' : undefined,
          }
          const label = (
            <Tooltip sticky>
              <strong>
                {dma.rank ? `#${dma.rank} ` : ''}
                {dma.name}
              </strong>
              <br />
              {dma.assessment ? assessmentLabel(dma.assessment) : 'No assessment'}
              {dma.confidence_band ? ` · ${dma.confidence_band} confidence` : ''}
              {dma.approximate ? <><br />Approximate area (centre point only)</> : null}
            </Tooltip>
          )
          const handlers = { click: () => onSelect(dma.dma_id) }
          return dma.geometry ? (
            <Polygon
              key={dma.dma_id}
              positions={dma.geometry.coordinates[0].map(([lon, lat]) => [lat, lon] as LatLngExpression)}
              pathOptions={style}
              eventHandlers={handlers}
            >
              {label}
            </Polygon>
          ) : (
            <Circle key={dma.dma_id} center={dma.centroid} radius={350} pathOptions={style} eventHandlers={handlers}>
              {label}
            </Circle>
          )
        })}
        {data.sites.map((site) => (
          <CircleMarker key={site.site_id} center={site.position} radius={4} pathOptions={{ color: '#111827', fillColor: '#ffffff', fillOpacity: 1, weight: 2 }}>
            <Tooltip>
              {site.name} ({site.site_type})
            </Tooltip>
          </CircleMarker>
        ))}
        {/* A fixed-size marker at each centre: the areas themselves are small at city zoom. */}
        {data.dmas.map((dma) => {
          const active = dma.assessment && dma.assessment !== 'normal'
          const colour = active && dma.confidence_band ? BAND_COLOUR[dma.confidence_band] : QUIET
          return (
            <CircleMarker
              key={`pin-${dma.dma_id}`}
              center={dma.centroid}
              radius={dma.dma_id === selected ? 13 : 10}
              pathOptions={{ color: '#ffffff', weight: 2, fillColor: colour, fillOpacity: 1 }}
              eventHandlers={{ click: () => onSelect(dma.dma_id) }}
            >
              <Tooltip permanent direction="center" className="rank-label">
                {dma.rank ?? '–'}
              </Tooltip>
            </CircleMarker>
          )
        })}
      </MapContainer>
      <ul className="flex flex-wrap gap-x-4 gap-y-1 border-t px-3 py-2 text-xs text-muted-foreground">
        {[
          ['#1f7a4d', 'High confidence'],
          ['#9a6a00', 'Medium'],
          ['#b3261e', 'Low'],
          ['#4b6785', 'No unusual pattern'],
        ].map(([colour, label]) => (
          <li key={label} className="flex items-center gap-1.5">
            <span className="size-2.5 rounded-full" style={{ background: colour }} aria-hidden /> {label}
          </li>
        ))}
        <li>Numbers are queue rank · dashed areas are approximate · synthetic locations</li>
      </ul>
    </div>
  )
}
