// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, cleanup, fireEvent, render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router';

let mockReducedMotion = false;
vi.mock('motion/react', async (importOriginal) => {
  const actual = await importOriginal<typeof import('motion/react')>();
  return {
    ...actual,
    useReducedMotion: () => mockReducedMotion,
  };
});

const disposeCalls = {
  renderer: 0,
  geometry: 0,
  material: 0,
};

vi.mock('three', () => {
  class MockDisposable {
    dispose = vi.fn(() => {
      disposeCalls.geometry += 1;
    });
    setAttribute = vi.fn();
  }
  class MockMaterial {
    dispose = vi.fn(() => {
      disposeCalls.material += 1;
    });
  }
  class MockObject3D {
    position = { x: 0, y: 0, z: 0, set: vi.fn(), copy: vi.fn() };
    rotation = { x: 0, y: 0, z: 0 };
    scale = { setScalar: vi.fn() };
    matrix = {};
    add = vi.fn();
    updateMatrix = vi.fn();
    lookAt = vi.fn();
    updateProjectionMatrix = vi.fn();
    aspect = 1;
  }
  class MockInstancedMesh extends MockObject3D {
    instanceMatrix = { needsUpdate: false };
    setMatrixAt = vi.fn();
  }
  class MockVector3 {
    x = 0;
    y = 0;
    z = 0;
    constructor(x = 0, y = 0, z = 0) {
      this.x = x;
      this.y = y;
      this.z = z;
    }
    lerpVectors = vi.fn();
  }
  return {
    Scene: class {
      fog = null;
      add = vi.fn();
    },
    FogExp2: class {},
    PerspectiveCamera: MockObject3D,
    WebGLRenderer: class {
      domElement = document.createElement('canvas');
      setPixelRatio = vi.fn();
      setSize = vi.fn();
      render = vi.fn();
      dispose = vi.fn(() => {
        disposeCalls.renderer += 1;
      });
    },
    AmbientLight: MockObject3D,
    DirectionalLight: MockObject3D,
    Group: MockObject3D,
    IcosahedronGeometry: MockDisposable,
    OctahedronGeometry: MockDisposable,
    TorusGeometry: MockDisposable,
    BufferGeometry: MockDisposable,
    SphereGeometry: MockDisposable,
    Float32BufferAttribute: class {},
    MeshPhysicalMaterial: MockMaterial,
    MeshBasicMaterial: MockMaterial,
    LineBasicMaterial: MockMaterial,
    Mesh: MockObject3D,
    InstancedMesh: MockInstancedMesh,
    LineSegments: MockObject3D,
    Object3D: MockObject3D,
    Vector3: MockVector3,
  };
});

import { LandingPage } from './LandingPage';
import { HeroDataLattice3D } from '../components/landing3d/HeroDataLattice3D';
import { WebGLStageGuard } from '../components/landing3d/WebGLStageGuard';
import { ConnectorOrbit3D } from '../components/landing3d/ConnectorOrbit3D';
import { WidgetPreview } from '../components/landing/WidgetPreview';
import { createPointerState } from '../components/landing/HyperspaceCanvas';

function setMatchMedia(reducedMotion: boolean) {
  Object.defineProperty(window, 'matchMedia', {
    writable: true,
    value: vi.fn().mockImplementation((query: string) => ({
      matches: reducedMotion && query.includes('prefers-reduced-motion'),
      media: query,
      onchange: null,
      addListener: vi.fn(),
      removeListener: vi.fn(),
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
      dispatchEvent: vi.fn(),
    })),
  });
}

describe('LandingPage 3D resilience and scenes', () => {
  const originalGetContext = HTMLCanvasElement.prototype.getContext;

  beforeEach(() => {
    disposeCalls.renderer = 0;
    disposeCalls.geometry = 0;
    disposeCalls.material = 0;
    mockReducedMotion = false;
    setMatchMedia(false);
    Element.prototype.scrollTo = vi.fn();
    HTMLCanvasElement.prototype.getContext = vi.fn().mockReturnValue(null);
  });

  afterEach(() => {
    cleanup();
    HTMLCanvasElement.prototype.getContext = originalGetContext;
    vi.unstubAllEnvs();
    vi.useRealTimers();
  });

  it('renders static fallback cleanly when WebGL getContext returns null', () => {
    const { container } = render(
      <MemoryRouter>
        <LandingPage />
      </MemoryRouter>,
    );

    const guard = container.querySelector('[data-webgl]');
    expect(guard?.getAttribute('data-webgl')).toBe('fallback');
    expect(container.querySelector('.lx-lattice-fallback')).not.toBeNull();
  });

  it('activates static fallback and disables toggle when prefers-reduced-motion is reduce', () => {
    mockReducedMotion = true;
    setMatchMedia(true);
    const { container } = render(
      <MemoryRouter>
        <LandingPage />
      </MemoryRouter>,
    );

    const root = container.querySelector('.lx');
    expect(root?.getAttribute('data-still')).toBe('true');

    const toggle = screen.getByRole('button', {
      name: /Animations reduced by your system setting/i,
    });
    expect((toggle as HTMLButtonElement).disabled).toBe(true);
    expect(toggle.textContent).toContain('REDUCED MOTION');
    expect(container.querySelector('.lx-lattice-fallback')).not.toBeNull();
  });

  it('toggles data-still and switches to fallback when user pauses motion', () => {
    HTMLCanvasElement.prototype.getContext = vi.fn().mockReturnValue({});
    const { container } = render(
      <MemoryRouter>
        <LandingPage />
      </MemoryRouter>,
    );

    const root = container.querySelector('.lx');
    expect(root?.getAttribute('data-still')).toBe('false');

    const toggle = screen.getByRole('button', { name: /Pause animations/i });
    fireEvent.click(toggle);

    expect(root?.getAttribute('data-still')).toBe('true');
    expect(container.querySelector('[data-webgl]')?.getAttribute('data-webgl')).toBe('fallback');
  });

  it('respects VITE_LANDING_3D_ENABLED=false kill switch even when WebGL is available', () => {
    vi.stubEnv('VITE_LANDING_3D_ENABLED', 'false');
    HTMLCanvasElement.prototype.getContext = vi.fn().mockReturnValue({});

    const { container } = render(
      <WebGLStageGuard
        still={false}
        fallback={<div data-testid="fallback-stage" />}
      >
        {() => <div data-testid="webgl-stage" />}
      </WebGLStageGuard>,
    );

    expect(container.querySelector('[data-testid="fallback-stage"]')).not.toBeNull();
    expect(container.querySelector('[data-testid="webgl-stage"]')).toBeNull();
  });

  it('disposes Three.js renderer, geometries, and materials on unmount and halts rAF when offscreen', () => {
    const rafCallbacks: FrameRequestCallback[] = [];
    const rafSpy = vi
      .spyOn(window, 'requestAnimationFrame')
      .mockImplementation((cb) => {
        rafCallbacks.push(cb);
        return rafCallbacks.length;
      });
    const cancelSpy = vi
      .spyOn(window, 'cancelAnimationFrame')
      .mockImplementation(() => {});

    const pointer = { current: createPointerState() };
    const { rerender, unmount } = render(
      <HeroDataLattice3D pointer={pointer} visible={true} dpr={2} />,
    );

    expect(rafSpy).toHaveBeenCalledTimes(1);

    // Simulate going offscreen (visible={false}): next frame should halt rAF
    rerender(<HeroDataLattice3D pointer={pointer} visible={false} dpr={2} />);
    const callsBeforeFrame = rafSpy.mock.calls.length;
    rafCallbacks[0]?.(performance.now());
    expect(rafSpy.mock.calls.length).toBe(callsBeforeFrame);

    unmount();
    expect(disposeCalls.renderer).toBe(1);
    expect(disposeCalls.geometry).toBeGreaterThanOrEqual(5);
    expect(disposeCalls.material).toBeGreaterThanOrEqual(5);

    rafSpy.mockRestore();
    cancelSpy.mockRestore();
  });

  it('renders all 7 data source labels in ConnectorOrbit3D and pauses WidgetPreview rotation on interaction', () => {
    vi.useFakeTimers();
    render(
      <>
        <ConnectorOrbit3D still={false} />
        <WidgetPreview
          still={false}
          embedTemplate='<script src="https://example.com/widget.js"></script>'
        />
      </>,
    );

    for (const label of [
      'POSTGRESQL',
      'MYSQL',
      'MONGODB',
      'PDF',
      'CSV · EXCEL',
      'SQLITE',
      'SHOPIFY',
    ]) {
      expect(screen.getAllByText(label).length).toBeGreaterThanOrEqual(1);
    }

    const formaBtn = screen.getByRole('button', { name: 'Forma' });
    fireEvent.click(formaBtn);
    expect(formaBtn.getAttribute('aria-pressed')).toBe('true');

    // Advance past the 4200ms auto-rotation interval — brand must stay on Forma
    act(() => {
      vi.advanceTimersByTime(5000);
    });
    expect(formaBtn.getAttribute('aria-pressed')).toBe('true');
  });
});
