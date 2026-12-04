import { lazy, Suspense, useEffect, useState } from "react";
const Dashboard=lazy(()=>import('./pages/Dashboard').then(module=>({default:module.Dashboard})));
const TeacherMobile=lazy(()=>import('./pages/TeacherMobile').then(module=>({default:module.TeacherMobile})));
import { LocalConnection } from "./components/LocalConnection";

function isTeacherRoute(): boolean {
  return typeof window !== "undefined" && window.location.hash.startsWith("#teacher");
}

export default function App() {
  const [teacherMode, setTeacherMode] = useState(isTeacherRoute);

  useEffect(() => {
    const syncRoute = () => setTeacherMode(isTeacherRoute());
    window.addEventListener("hashchange", syncRoute);
    return () => window.removeEventListener("hashchange", syncRoute);
  }, []);

  if (teacherMode) {
    return <Suspense fallback={<p role="status">Đang mở trang…</p>}><TeacherMobile /></Suspense>;
  }

  return import.meta.env.DEV ? (
    <LocalConnection>
      <Suspense fallback={<p role="status">Đang mở thiết bị…</p>}><Dashboard /></Suspense>
    </LocalConnection>
  ) : (
    <Suspense fallback={<p role="status">Đang mở thiết bị…</p>}><Dashboard /></Suspense>
  );
}
