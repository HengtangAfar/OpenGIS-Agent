import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { ChevronDown } from "lucide-react";
import { useStudioStore } from "../store/useStudioStore";
import { BASEMAP_GROUPS, BASEMAP_OPTIONS, type BasemapKind } from "../types/studio";

export function BasemapPicker() {
  const { basemap, basemapLabels, setBasemap, setBasemapLabels } = useStudioStore();
  const [open, setOpen] = useState(false);
  const [position, setPosition] = useState<{ top: number; left: number; maxHeight: number } | null>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const panel = useRef<HTMLDivElement>(null);
  const focusOnOpen = useRef(false);
  const currentLabel = BASEMAP_OPTIONS.find(([id]) => id === basemap)?.[1] ?? basemap;

  useLayoutEffect(() => {
    if (!open) return;
    const updatePosition = () => {
      const rect = trigger.current?.getBoundingClientRect();
      if (!rect) return;
      const top = rect.bottom + 6;
      setPosition({
        top,
        left: Math.max(8, Math.min(rect.left, window.innerWidth - 288)),
        maxHeight: Math.max(100, window.innerHeight - top - 8),
      });
    };
    updatePosition();
    window.addEventListener("resize", updatePosition);
    window.addEventListener("scroll", updatePosition, true);
    return () => {
      window.removeEventListener("resize", updatePosition);
      window.removeEventListener("scroll", updatePosition, true);
    };
  }, [open]);

  useEffect(() => {
    if (!open) return;
    const onPointerDown = (event: PointerEvent) => {
      if (event.target instanceof Node && !trigger.current?.contains(event.target) && !panel.current?.contains(event.target)) {
        setOpen(false);
      }
    };
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        setOpen(false);
        trigger.current?.focus();
      }
    };
    document.addEventListener("pointerdown", onPointerDown);
    document.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("pointerdown", onPointerDown);
      document.removeEventListener("keydown", onKeyDown);
    };
  }, [open]);

  useEffect(() => {
    if (open && position && focusOnOpen.current) {
      panel.current?.querySelector<HTMLInputElement>('input[type="radio"]:checked')?.focus();
      focusOnOpen.current = false;
    }
  }, [open, position]);

  const select = (kind: BasemapKind) => {
    setBasemap(kind);
    setOpen(false);
    trigger.current?.focus();
  };

  return <>
    <button
      ref={trigger} type="button" className="strip-select inline-flex items-center gap-1.5"
      aria-label={`底图，当前为 ${currentLabel}`} aria-expanded={open} aria-controls="basemap-picker"
      onClick={() => {
        if (!open) {
          focusOnOpen.current = true;
          setPosition(null);
        }
        setOpen(!open);
      }}
    >
      底图 · {currentLabel} <ChevronDown size={13} aria-hidden="true" />
    </button>
    {open && position && createPortal(
      <div
        ref={panel} id="basemap-picker" role="group" aria-label="底图选项"
        style={{ position: "fixed", top: position.top, left: position.left, maxHeight: position.maxHeight }}
        className="z-50 w-[280px] max-w-[calc(100vw-16px)] overflow-y-auto rounded-lg border border-slate-200 bg-white p-3 text-sm text-slate-800 shadow-lg"
      >
        {BASEMAP_GROUPS.map((group) => <fieldset key={group.label} className="mb-2">
          <legend className="mb-1 text-xs font-semibold text-slate-500">{group.label}</legend>
          {group.options.map(([id, label]) => <label key={id} className="flex cursor-pointer items-center gap-2 rounded px-2 py-1 hover:bg-slate-50">
            <input type="radio" name="canvas-basemap" value={id} checked={basemap === id} onChange={() => select(id)} />
            {label}
          </label>)}
        </fieldset>)}
        <div className="mt-2 border-t border-slate-200 pt-2">
          <label className="flex cursor-pointer items-center gap-2 px-2 py-1">
            <input type="checkbox" checked={basemapLabels} onChange={(e) => void setBasemapLabels(e.target.checked)} />
            显示底图注记
          </label>
          <p className="px-2 text-xs text-slate-500">对 CARTO、Esri 和天地图生效</p>
        </div>
      </div>,
      document.body
    )}
  </>;
}
