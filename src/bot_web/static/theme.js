// Dimuat di <head> supaya halaman tidak berkedip dari terang ke gelap.
const savedTheme = localStorage.getItem('theme');
if (savedTheme === 'light' || savedTheme === 'dark') document.documentElement.dataset.theme = savedTheme;
