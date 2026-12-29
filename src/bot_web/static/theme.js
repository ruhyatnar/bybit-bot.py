// Dimuat di <head> agar tema OLED gelap langsung aktif tanpa kedip terang.
const savedTheme = localStorage.getItem('theme');
document.documentElement.dataset.theme = savedTheme === 'light' ? 'light' : 'dark';
