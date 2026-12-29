if ('serviceWorker' in navigator) {
    window.addEventListener('load', function() {
        navigator.serviceWorker.register('/sw.js').then(function(registration) {
            // Registration was successful
            console.log('ServiceWorker registration successful with scope: ', registration.scope);
        }, function(err) {
            // registration failed :(
            console.log('ServiceWorker registration failed: ', err);
        });
    });
}

var isEmpty = function(object) {
    return (object === undefined || object === null);
}

var contains = function(object, ...containsObjects) {
    var doesContain = false;

    for(var containsObject of containsObjects) {
        if(object.indexOf(containsObject) !== -1) {
            doesContain = true;
            break;
        }
    }

    return doesContain;
}

var addClass = function(element, className) {
    var newClass = element.getAttribute('class') + ' ' + className;
    newClass = newClass.replace(/  +/g, ' ');
    element.setAttribute('class', newClass);
}

var removeClass = function(element, className) {
    var currentClass = element.getAttribute('class');
    
    if(!isEmpty(currentClass)) {
        var newClass = currentClass.replace(className, '');
        newClass = newClass.replace(/  +/g, ' ');
        element.setAttribute('class', newClass)
    }
}

var switchClass = function(element, oldClass, newClass) {
    var currentClass = element.getAttribute('class');
    if(!isEmpty(currentClass)) {
        element.setAttribute('class', currentClass.replace(oldClass, newClass));
    }
}

var hasLocalStorage = !isEmpty(typeof(Storage));

var hideDialog = function(dialogId) {
    var dialog = document.querySelector(`#${dialogId}`);

    if(!isEmpty(dialog)) {
        if(contains(dialog.getAttribute('class'), 'shown', 'hidden')) {
            switchClass(dialog, 'shown', 'hidden');
        } else {
            addClass(dialog, 'hidden');
        }
    }

    removeClass(document.querySelector('#html'), 'noScroll');
}

var showDialog = function(dialogId) {
    var dialog = document.querySelector(`#${dialogId}`);

    if(!isEmpty(dialog)) {
        if(contains(dialog.getAttribute('class'), 'shown', 'hidden')) {
            switchClass(dialog, 'hidden', 'shown');
        } else {
            addClass(dialog, 'shown')
        }
    }

    addClass(document.querySelector('#html'), 'noScroll');
}

var getValue = function(key) {
    if(hasLocalStorage) {
        return localStorage.getItem(key);
    }
}

var storeValue = function(key, value) {
    if(hasLocalStorage) {
        localStorage.setItem(key, value);
        getValue(key);
    }
}

var applyTheme = function(theme) {
    var stylesheet = document.querySelector('#stylesheet');
    var href = theme === 'dark' ? 'main-dark.css?ver=4' : 'main-light.css?ver=4';

    if(stylesheet.getAttribute('href') !== href) {
        stylesheet.setAttribute('href', href);
    }

    // The button names the theme you would switch to
    var toggle = document.querySelector('#theme-toggle');
    if(!isEmpty(toggle)) {
        toggle.textContent = theme === 'dark' ? 'Light' : 'Dark';
    }
}

// Storage can be blocked, in which case the choice just isn't remembered
var savedTheme = function() {
    try { return getValue('theme'); } catch(e) { return null; }
}

var currentTheme = savedTheme() || (window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light');

var toggleTheme = function() {
    currentTheme = currentTheme === 'dark' ? 'light' : 'dark';
    applyTheme(currentTheme);
    try { storeValue('theme', currentTheme); } catch(e) { /* not saved */ }
}

// Runs from the head, so a dark page never flashes light
applyTheme(currentTheme);
document.addEventListener('DOMContentLoaded', function() {
    applyTheme(currentTheme);
});

// The bar that stops iOS blurring the top of the Home Screen app (see main-unthemed.css)
document.addEventListener('DOMContentLoaded', function() {
    var topEdge = document.createElement('div');
    topEdge.id = 'top-edge';
    topEdge.setAttribute('aria-hidden', 'true');
    document.body.prepend(topEdge);
});
