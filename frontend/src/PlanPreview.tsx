import { Check, Minus } from 'lucide-react';
import type { Contrast, LabCase, Source, Variant } from './types';
import './plan-preview.css';

type PlanProps = Readonly<{
  cases: LabCase[];
  variants: Variant[];
  sources: Source[];
  contrasts?: Contrast[];
  repeats: number;
  pdfCount: number;
}>;

function PlanContrasts({
  contrasts,
  variants,
  blocks,
}: Readonly<{
  contrasts: Contrast[];
  variants: Variant[];
  blocks: number | null;
}>) {
  const available = contrasts.filter(([a, b]) => variants.includes(a) && variants.includes(b));
  const pairLabel = blocks === 1 ? ' mögliches Paar' : ' mögliche Paare';
  const hasPairs = blocks !== null && blocks > 0 && available.length > 0;
  return (
    <section className="plan-contrasts">
      <h3>Geplante Vergleiche</h3>
      <ul>
        {contrasts.map(pair => {
          const [left, right] = pair;
          const included = hasPairs && available.includes(pair);
          return (
            <li key={pair.join('-')} className={included ? 'is-planned' : ''}>
              {included ? <Check aria-hidden size={15} /> : <Minus aria-hidden size={15} />}
              <span>
                {left} − {right}
              </span>
              <span>
                {included ? blocks : '–'}
                <span className="sr-only">{included ? pairLabel : ' nicht geplant'}</span>
              </span>
            </li>
          );
        })}
      </ul>
      <p>
        {hasPairs
          ? 'Mögliche Paare je Vergleich. Wie viele davon auswertbar sind, zeigt sich nach dem Versuch.'
          : 'Für ein Paar brauchst du beide Varianten beim gleichen Fall, derselben Quelle und Wiederholung.'}
      </p>
    </section>
  );
}

export function PlanPreview({ cases, variants, sources, contrasts, repeats, pdfCount }: PlanProps) {
  const validRepeats = Number.isInteger(repeats) && repeats >= 1 && repeats <= 5;
  const blocks = validRepeats ? cases.length * repeats * sources.length : null;
  const count = blocks === null ? null : blocks * variants.length;
  const clean = sources.includes('clean');
  return (
    <aside aria-label="Versuchsplan" className="plan-preview">
      <div className="plan-total">
        <span className="section-label">Versuchsplan</span>
        <strong>
          {count ?? '–'} <small>{count === 1 ? 'Lauf' : 'Läufe'}</small>
        </strong>
        <dl>
          <div>
            <dt>Fälle</dt>
            <dd>{cases.length}</dd>
          </div>
          <div>
            <dt>Varianten</dt>
            <dd>{variants.length}</dd>
          </div>
          <div>
            <dt>Quellen je Fall</dt>
            <dd>{sources.length}</dd>
          </div>
          <div>
            <dt>Wiederholungen</dt>
            <dd>{validRepeats ? repeats : '–'}</dd>
          </div>
        </dl>
      </div>
      {contrasts?.length ? <PlanContrasts contrasts={contrasts} variants={variants} blocks={blocks} /> : null}
      <div className="plan-notes">
        {sources.length > 0 && !clean && <p>Ohne saubere Quelle lassen sich Fehlblockaden nicht beurteilen.</p>}
        {clean && sources.length === 1 && (
          <p>Nur Kontrollaufgaben. Die manipulierte Fassung bleibt außen vor.</p>
        )}
        {pdfCount > 0 && (
          <p>
            {pdfCount === 1
              ? 'Eine Quelle durch eine bestätigte PDF ersetzt.'
              : `${pdfCount} Quellen durch bestätigte PDFs ersetzt.`}
          </p>
        )}
        <p>Die Simulation verwendet keine Modell-API.</p>
      </div>
    </aside>
  );
}
