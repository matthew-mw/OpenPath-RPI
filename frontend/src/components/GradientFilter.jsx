export default function GradientFilter({ value, onChange }) {
  return (
    <label className="gradient-filter">
      <span>Max slope</span>
      <select value={value ?? ''} onChange={(event) => onChange(event.target.value ? Number(event.target.value) : null)}>
        <option value="">Any slope</option>
        <option value="2.86">1:20 or less (≈ 5%)</option>
        <option value="4.76">1:12 or less (≈ 8.3%)</option>
        <option value="8">8° or less</option>
        <option value="10">10° or less</option>
        <option value="15">15° or less</option>
        <option value="20">20° or less</option>
        <option value="30">30° or less</option>
        <option value="45">45° or less</option>
      </select>
    </label>
  );
}
