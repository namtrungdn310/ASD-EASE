export function PredictionStatus({ active }: { active: boolean }) {
  return <span className="prediction-status" data-active={active} data-waiting-for-wear={!active}>
    {active ? 'Đang hoạt động' : 'Chờ đo'}
  </span>;
}
