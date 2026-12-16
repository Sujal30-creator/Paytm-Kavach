"use client";

import { useEffect, useId, useRef, useState } from "react";
import { KavachMark, MenuDotsIcon, ResetIcon, SoundOffIcon, SoundOnIcon } from "@/components/Icons";
import type { Copy } from "@/lib/copy";
import type { Language } from "@/lib/types";

interface AppHeaderProps {
  copy: Copy;
  language: Language;
  onLanguageChange: (language: Language) => void;
  soundEnabled: boolean;
  onSoundToggle: () => void;
  onNewSession: () => void;
  onBrandClick: () => void;
  /** Language controls are disabled while a request is running or the microphone is open. */
  languageLocked: boolean;
}

/**
 * The header: identity, language switch and one overflow menu (sound preference and new session).
 * Everything is at least 44 px high. The same three controls are used at every width, so nothing is cramped at
 * 320 px.
 */
export function AppHeader({
  copy,
  language,
  onLanguageChange,
  soundEnabled,
  onSoundToggle,
  onNewSession,
  onBrandClick,
  languageLocked,
}: AppHeaderProps) {
  const [menuOpen, setMenuOpen] = useState(false);
  const menuId = useId();
  const wrapperRef = useRef<HTMLDivElement | null>(null);
  const triggerRef = useRef<HTMLButtonElement | null>(null);

  useEffect(() => {
    if (!menuOpen) return;
    const closeOnOutsidePointer = (event: PointerEvent) => {
      if (wrapperRef.current && !wrapperRef.current.contains(event.target as Node)) setMenuOpen(false);
    };
    const closeOnEscape = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        setMenuOpen(false);
        triggerRef.current?.focus();
      }
    };
    document.addEventListener("pointerdown", closeOnOutsidePointer);
    document.addEventListener("keydown", closeOnEscape);
    return () => {
      document.removeEventListener("pointerdown", closeOnOutsidePointer);
      document.removeEventListener("keydown", closeOnEscape);
    };
  }, [menuOpen]);

  return (
    <header className="k-header">
      <div className="k-header__inner">
        <button type="button" className="k-brand" onClick={onBrandClick} aria-label={`${copy.brand.logoLabel}: ${copy.journey.backHome}`}>
          <KavachMark className="k-brand__mark" />
          <span className="k-brand__text">
            <span className="k-brand__prefix">{copy.brand.wordmarkPrefix}</span> {copy.brand.name}
          </span>
        </button>

        <div className="k-seg k-seg--dark" role="group" aria-label={copy.header.languageGroup}>
          <button
            type="button"
            className="k-seg__button"
            aria-pressed={language === "en"}
            aria-label={copy.header.english}
            lang="en"
            disabled={languageLocked}
            onClick={() => onLanguageChange("en")}
          >
            {copy.header.englishShort}
          </button>
          <button
            type="button"
            className="k-seg__button"
            aria-pressed={language === "hi"}
            aria-label={copy.header.hindi}
            lang="hi"
            disabled={languageLocked}
            onClick={() => onLanguageChange("hi")}
          >
            हिन्दी
          </button>
        </div>

        <div className="k-menu" ref={wrapperRef}>
          <button
            ref={triggerRef}
            type="button"
            className="k-iconbtn"
            aria-label={copy.header.menu}
            aria-expanded={menuOpen}
            aria-controls={menuId}
            onClick={() => setMenuOpen((open) => !open)}
          >
            <MenuDotsIcon />
          </button>
          {menuOpen ? (
            <div id={menuId} className="k-menu__panel" role="group" aria-label={copy.header.menuTitle}>
              <button
                type="button"
                role="switch"
                aria-checked={soundEnabled}
                className="k-menu__item"
                onClick={onSoundToggle}
              >
                {soundEnabled ? <SoundOnIcon /> : <SoundOffIcon />}
                <span>
                  <strong>
                    {copy.header.soundLabel}: {soundEnabled ? copy.header.stateOn : copy.header.stateOff}
                  </strong>
                  <small>{copy.header.soundHelp}</small>
                </span>
              </button>
              <button
                type="button"
                className="k-menu__item"
                onClick={() => {
                  setMenuOpen(false);
                  // The menu is about to unmount. Move focus to the trigger first so the dialog opened by
                  // onNewSession returns focus to a control that still exists when it closes.
                  triggerRef.current?.focus();
                  onNewSession();
                }}
              >
                <ResetIcon />
                <span>
                  <strong>{copy.header.newSession}</strong>
                  <small>{copy.header.newSessionHelp}</small>
                </span>
              </button>
            </div>
          ) : null}
        </div>
      </div>
    </header>
  );
}
