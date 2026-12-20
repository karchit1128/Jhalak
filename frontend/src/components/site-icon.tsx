const paths = {
  camera: "M14.5 4h-5L7 7H4a2 2 0 0 0-2 2v9a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2V9a2 2 0 0 0-2-2h-3l-2.5-3ZM15.5 13a3.5 3.5 0 1 1-7 0 3.5 3.5 0 0 1 7 0Z",
  folder: "M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V7Z M3 11h18",
  archive: "M3 4h18v5H3zM5 9v11h14V9m-9 4h4",
  plus: "M12 5v14M5 12h14",
  check: "m5 12 4 4L19 6",
  link: "M10 13.5a4 4 0 0 0 5.7 0l3.5-3.5a4 4 0 0 0-5.7-5.7l-2 2m2.5 4.2a4 4 0 0 0-5.7 0l-3.5 3.5a4 4 0 0 0 5.7 5.7l2-2",
  copy: "M9 8h11v12H9z M15 8V4H4v12h5",
  arrow: "M4 12h15m-6-6 6 6-6 6",
  back: "M20 12H5m6 6-6-6 6-6",
  upload: "M12 16V4m-5 5 5-5 5 5M4 16v3a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-3",
  trash: "M4 7h16M9 7V4h6v3m3 0-1 13H7L6 7m4 4v5m4-5v5",
  photos: "M4 5h16v14H4z M4 16l5-5 4 4 3-3 4 4 M16.5 8.5h.01",
  shield: "M12 22s7-3 7-10V5l-7-3-7 3v7c0 7 7 10 7 10ZM9 12l2 2 4-4",
  signOut: "M11 4H5v16h6m3-4 4-4-4-4m-5 4h9",
  signIn: "M13 4h6v16h-6m-3-4 4-4-4-4m-5 4h9",
  user: "M16 7a4 4 0 1 1-8 0 4 4 0 0 1 8 0ZM5 21v-2a4 4 0 0 1 4-4h6a4 4 0 0 1 4 4v2",
  userPlus: "M14 7a4 4 0 1 1-8 0 4 4 0 0 1 8 0ZM3 21v-2a4 4 0 0 1 4-4h6a4 4 0 0 1 4 4v2m2-14v6m-3-3h6",
  auto: "M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18Zm0 0v18",
  light: "M16 12a4 4 0 1 1-8 0 4 4 0 0 1 8 0ZM12 2v2m0 16v2M2 12h2m16 0h2M5 5l1.5 1.5m11 11L19 19M5 19l1.5-1.5m11-11L19 5",
  dark: "M20.8 14.2A9 9 0 0 1 9.8 3.2a9 9 0 1 0 11 11Z",
  refresh: "M20 5v5h-5M4 19v-5h5m11-4a8 8 0 0 0-13-4m-3 8a8 8 0 0 0 13 4",
  search: "M16 10a6 6 0 1 1-12 0 6 6 0 0 1 12 0Zm-1.8 4.2L20 20",
  download: "M12 4v12m-5-5 5 5 5-5M4 16v3a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-3",
  select: "M9 4H4v5m11-5h5v5M4 15v5h5m11-5v5h-5M8 12l3 3 5-6",
  expand: "M9 4H4v5m11-5h5v5M4 15v5h5m11-5v5h-5",
  zoomIn: "M16 10a6 6 0 1 1-12 0 6 6 0 0 1 12 0Zm-1.8 4.2L20 20M7.5 10h5M10 7.5v5",
  zoomOut: "M16 10a6 6 0 1 1-12 0 6 6 0 0 1 12 0Zm-1.8 4.2L20 20M7.5 10h5",
  close: "m6 6 12 12M6 18 18 6",
};

export function SiteIcon({ name }: { name: keyof typeof paths }) {
  return (
    <svg width="20" height="20" viewBox="0 0 24 24" fill="none" aria-hidden="true"
      stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round">
      <path d={paths[name]} />
    </svg>
  );
}
