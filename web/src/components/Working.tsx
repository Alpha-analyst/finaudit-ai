import type { Calc } from "../api";

export function Working({ calc }: { calc: Calc }) {
  return (
    <section className="working" aria-label="The calculation">
      <p className="formula"><span>{calc.formula}</span><b>{calc.display}</b></p>
      {calc.inputs.length > 0 && (
        <table>
          <tbody>
            {calc.inputs.map((i, k) => (
              <tr key={k}>
                <td>{i.name}</td>
                <td className="n">{i.display}</td>
                <td className="src">{i.source ? (i.source.page ? `report p. ${i.source.page}` : i.source.where) : ""}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {calc.steps.length > 0 && <ul>{calc.steps.map((s, k) => <li key={k}>{s}</li>)}</ul>}
    </section>
  );
}
