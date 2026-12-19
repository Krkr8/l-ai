import { useEffect, useState } from "react";

type About = { version: string; port: number };

export function App() {
  const [about, setAbout] = useState<About>();
  useEffect(() => {
    fetch("/api/about")
      .then((answer) => answer.json())
      .then(setAbout);
  }, []);
  return (
    <main>
      <img src="/icon.svg" alt="" width="72" height="72" />
      <h1>L-Ai</h1>
      {about && <p>Version {about.version} is running on this computer.</p>}
    </main>
  );
}
