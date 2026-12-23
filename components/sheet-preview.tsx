import { Chip, type Tone } from "@/components/ui/chip";
import { cn } from "@/lib/utils";

type Row = { name: string; company: string; title: string; fit: [string, Tone]; email: string; result: [string, Tone] };

const ROWS: Row[] = [
  {
    name: "Priya Nair",
    company: "Kitebase",
    title: "Head of Support",
    fit: ["Good fit", "good"],
    email: "Ticket routing at Kitebase",
    result: ["Interested", "good"],
  },
  {
    name: "Marta Kowalska",
    company: "Fernhill Outdoor",
    title: "Customer Experience",
    fit: ["Good fit", "good"],
    email: "Before the next peak season",
    result: ["Asked a question", "blue"],
  },
  {
    name: "Tom Whitfield",
    company: "Univ. of Eastmoor",
    title: "Student",
    fit: ["Poor fit", "warn"],
    email: "",
    result: ["Left out", "neutral"],
  },
  {
    name: "Ananya Iyer",
    company: "Loomcraft",
    title: "Founder",
    fit: ["Good fit", "good"],
    email: "200 order questions a day",
    result: ["Not now", "warn"],
  },
];
const HEADINGS = ["Name", "Company", "Job title", "Fit", "First email", "Result"];

/** The product in one picture: the visitor's own spreadsheet, with three more columns that fill themselves in. */
export function SheetPreview() {
  return (
    <figure className="mt-14">
      <div className="overflow-x-auto rounded-xl border bg-card shadow-xl shadow-primary/10">
        <table className="w-full min-w-[52rem] border-collapse text-left text-sm">
          <thead>
            <tr className="bg-secondary/60 text-center font-mono text-xs text-muted-foreground">
              <th className="w-10 border-r border-b" aria-hidden />
              {HEADINGS.map((name, i) => (
                <th key={name} aria-hidden className={cn("border-r border-b py-1 font-normal last:border-r-0", i > 2 && "bg-accent text-primary")}>
                  {"ABCDEF"[i]}
                </th>
              ))}
            </tr>
            <tr>
              <td className="border-r border-b bg-secondary/60 text-center font-mono text-xs text-muted-foreground">1</td>
              {HEADINGS.map((name, i) => (
                <th key={name} scope="col" className={cn("border-r border-b px-3 py-2.5 font-semibold last:border-r-0", i > 2 && "bg-accent/50 text-primary")}>
                  {name}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {ROWS.map((row, r) => {
              const mine = [row.name, row.company, row.title];
              const added = [
                <Chip key="fit" tone={row.fit[1]}>{row.fit[0]}</Chip>,
                row.email,
                <Chip key="result" tone={row.result[1]}>{row.result[0]}</Chip>,
              ];
              return (
                <tr key={row.name}>
                  <td className="border-r border-b bg-secondary/60 text-center font-mono text-xs text-muted-foreground">{r + 2}</td>
                  {mine.map((text) => (
                    <td key={text} className="border-r border-b px-3 py-2.5">
                      {text}
                    </td>
                  ))}
                  {added.map((cell, i) => (
                    <td key={i} className="border-r border-b bg-accent/25 px-3 py-2.5 last:border-r-0">
                      {/* Column by column, top to bottom: the order in which the agent works */}
                      <span className="arrive inline-block" style={{ animationDelay: `${0.5 + i * 0.9 + r * 0.18}s` }}>
                        {cell}
                      </span>
                    </td>
                  ))}
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      <figcaption className="mt-3 text-sm text-muted-foreground">
        Columns A to C are yours. The agent fills in the rest. The people in this example are made up.
      </figcaption>
    </figure>
  );
}
