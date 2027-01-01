/** Runs in the page's head, before anything is drawn. */
export const THEME_SCRIPT = `try{var t=localStorage.getItem("qamind:theme");document.documentElement.classList.toggle("dark",t==="dark"||(t!=="light"&&matchMedia("(prefers-color-scheme: dark)").matches))}catch(e){}`;
