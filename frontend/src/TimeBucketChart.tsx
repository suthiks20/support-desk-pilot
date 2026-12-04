import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";

export type BucketSeries = {
  arm: string;
  firstAssignment: number;
  wrongQueue: number;
  approval: number;
  idle: number;
  active: number;
};

export default function TimeBucketChart({ data }: { data: BucketSeries[] }) {
  return (
    <div className="mt-2 h-64 w-full" role="img" aria-label="Stacked chart of mean ticket hours by time bucket and experiment arm">
      <ResponsiveContainer width="100%" height="100%">
        <BarChart data={data}>
          <CartesianGrid strokeDasharray="3 3" vertical={false} />
          <XAxis dataKey="arm" tick={{ fontSize: 12 }} />
          <YAxis unit="h" tick={{ fontSize: 12 }} />
          <Tooltip />
          <Legend />
          <Bar dataKey="firstAssignment" name="First-assignment wait" stackId="time" fill="#477b64" />
          <Bar dataKey="wrongQueue" name="Wrong-queue time" stackId="time" fill="#d68d36" />
          <Bar dataKey="approval" name="Approval wait" stackId="time" fill="#6688a0" />
          <Bar dataKey="idle" name="Idle time" stackId="time" fill="#a6b0a7" />
          <Bar dataKey="active" name="Active work" stackId="time" fill="#304b41" />
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}