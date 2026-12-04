/** The class names that apply, in order: `classes('btn', primary && 'btn--primary')`. */
export const classes = (...names: (string | false | null | undefined)[]): string => names.filter(Boolean).join(' ');
