import EntrancePicker from './EntrancePicker.jsx';
import SearchField from './SearchField.jsx';
import StairsToggle from './StairsToggle.jsx';
import GradientFilter from './GradientFilter.jsx';

export default function ControlPanel({
  buildings,
  start,
  end,
  onStartChange,
  onEndChange,
  onSwap,
  startEntranceId,
  onStartEntranceChange,
  endEntranceId,
  onEndEntranceChange,
  avoidStairs,
  onAvoidStairsChange,
  sameBuildingWarning,
  noRouteWarning,
  noRouteMessage,
  routeLoading,
  routeError,
  userPosition,
  locationStatus,
  onNeedLocation,
  graphStats,
  maxGradient,
  onMaxGradientChange,
}) {
  return (
    <section className="control-panel" aria-label="Route controls" data-no-pan>
      <header className="control-panel-header">
        <span className="brand-wordmark">OpenPath RPI</span>
        <span className="brand-subtitle">Accessible RPI Routes</span>
        {graphStats && (
          <div className="graph-stats-bar" aria-label="Campus graph status">
            <span>{graphStats.nodes} nodes</span>
            <span>{graphStats.edges} paths</span>
            <span>{graphStats.connected_components} connected areas</span>
          </div>
        )}
      </header>

      {routeLoading && <p className="control-panel-hint" role="status">Finding a route…</p>}
      {routeError && <p className="control-panel-warning" role="alert">Route request failed: {routeError}</p>}
      {sameBuildingWarning && (
        <p className="control-panel-warning" role="alert">
          You are not going anywhere: choose two different locations.
        </p>
      )}
      {noRouteWarning && (
        <p className="control-panel-warning" role="alert">
          {noRouteMessage || 'No accessible path found between these buildings.'}
        </p>
      )}

      <div className="control-panel-fields">
        <SearchField
          label="Starting point"
          dotClass="search-dot-start"
          buildings={buildings}
          value={start}
          onChange={onStartChange}
          excludeId={end?.id}
          placeholder="Choose starting point"
          userPosition={userPosition}
          onNeedLocation={onNeedLocation}
          showNearestShortcut
        />
        <EntrancePicker
          label="Start entrance"
          entrances={start?.entrances}
          selectedId={startEntranceId}
          onChange={onStartEntranceChange}
        />
        <SearchField
          label="Destination"
          dotClass="search-dot-end"
          buildings={buildings}
          value={end}
          onChange={onEndChange}
          excludeId={start?.id}
          placeholder="Choose destination"
          userPosition={userPosition}
          onNeedLocation={onNeedLocation}
        />
        <EntrancePicker
          label="Destination entrance"
          entrances={end?.entrances}
          selectedId={endEntranceId}
          onChange={onEndEntranceChange}
        />
        {(start || end) && (
          <button
            type="button"
            className="swap-button"
            onMouseDown={(e) => e.preventDefault()}
            onClick={onSwap}
            aria-label="Swap starting point and destination"
            data-no-pan
          >
            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" aria-hidden="true">
              <path d="M7 4v13M7 4 3 8M7 4l4 4" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
              <path d="M17 20V7M17 20l4-4M17 20l-4-4" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
            </svg>
          </button>
        )}
      </div>

      {locationStatus === 'denied' && (
        <p className="control-panel-hint" role="status">
          Location Services are blocked: allow it in the browser to sort nearby entrances.
        </p>
      )}
      {locationStatus === 'unsupported' && (
        <p className="control-panel-hint" role="status">
          This browser cannot share location.
        </p>
      )}
      {locationStatus === 'locating' && (
        <p className="control-panel-hint" role="status">
          Finding your location…
        </p>
      )}
      {locationStatus === 'ready' && (
        <p className="control-panel-hint" role="status">
          Nearby entrances are listed closest first.
        </p>
      )}
      {locationStatus === 'error' && (
        <p className="control-panel-hint" role="status">
          Your location could not be found. Try the location button again or choose a starting point.
        </p>
      )}

      <StairsToggle checked={avoidStairs} onChange={onAvoidStairsChange} />
      <GradientFilter value={maxGradient} onChange={onMaxGradientChange} />

      <footer className="control-panel-footer">
        <a href="#/about">About OpenPath RPI</a>
      </footer>
    </section>
  );
}
