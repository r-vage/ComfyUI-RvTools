/** A view of the current project. A revision identifies a completion, even if its pixels are shared. */
export class Gallery {
    constructor(form) {
        this.form = form;
        const {config:c} = form;
        this.takes = new Map();
        this.output = new Set(c.output_picks);
        const collect = (history, row, slot) => history.forEach((take, index) => {
            const number = take.number ?? index + 1;
            const item = {...take, number, slot:take.slot ?? slot, row};
            if (!this.takes.has(number)) this.takes.set(number, []);
            this.takes.get(number).push(item);
            if (!c.output_picks && row?.pick === index) this.output.add(item.revision);
        });
        c.shots.forEach((row, i) => collect(row.takes, row, i + 1));
        for (const history of c.extra_takes ?? []) collect(history);
        for (const rows of this.takes.values()) rows.sort((a, b) => a.slot - b.slot);
        this.numbers = [...this.takes.keys()].sort((a,b) => a - b);
        this.all = this.numbers.flatMap(n => this.takes.get(n));
        this.current = this.all.find(t => t.revision === form.editor.completion)
            ?? this.takes.get(this.numbers.at(-1))?.[0];
        this.number = this.current?.number;
        this.rows = this.takes.get(this.number) ?? [];
        this.imagesOnLeft = form.focus === 'Generation' && form.editor.images && !form.editor.plan && !!this.current;
    }
    get variants() {
        return this.all.filter(item => item.slot === this.current?.slot);
    }
    get groups() {
        if (this.form.config.output_picks) {
            return this.numbers.map(number => [number, this.takes.get(number).filter(item => this.picked(item))]);
        }
        // Legacy projects send one primary pick per shot in plan order.
        const byShot = new Map(this.all.filter(item => this.picked(item)).map(item => [item.row, item]));
        const groups = [];
        for (const row of this.form.config.shots) {
            const item = byShot.get(row);
            if (!item) continue;
            if (groups.at(-1)?.[0] !== item.number) groups.push([item.number,[]]);
            groups.at(-1)[1].push(item);
        }
        return groups;
    }
    view(item) {
        const form = this.form;
        form.compare = form.review = form.showReference = form.drawing = false;
        form.edit(({editor}) => {
            editor.completion = item.revision;
            if (item.row && form.focus === 'Generation') editor.shot = item.row.id;
            editor.plan = false;
        });
    }
    move(axis, delta) {
        if (!this.current) return;
        const next = (list, value) => list[(list.indexOf(value) + delta + list.length) % list.length];
        if (axis === 'take') {
            const rows = this.takes.get(next(this.numbers, this.number));
            this.view(rows.find(item => item.slot === this.current.slot) ?? rows[0]);
        } else this.view(next(this.rows, this.current));
    }
    picked(item) { return this.output.has(item.revision); }
    choose(items, value) {
        const form = this.form;
        form.edit(({config}) => {
            for (const item of items) {
                if (value) this.output.add(item.revision);
                else this.output.delete(item.revision);
            }
            config.output_picks = this.all.filter(t => this.picked(t)).map(t => t.revision);
            if (!config.output_picks.length) form.review = false;
            // Keep the original primary pick useful to older single-choice readers.
            for (const row of config.shots) row.pick = row.takes.findLastIndex(t => this.picked(t));
        });
    }
}
