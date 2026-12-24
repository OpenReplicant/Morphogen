/* The most memory that a program had from malloc at one time, written to the file $HEAP_OUT at its end. For LD_PRELOAD. */
#define _GNU_SOURCE
#include <dlfcn.h>
#include <malloc.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
static size_t now, most;
static void add(void *p) { if (p) { now += malloc_usable_size(p); if (now > most) most = now; } }
void *malloc(size_t n) { static void *(*f)(size_t); if (!f) f = dlsym(RTLD_NEXT, "malloc"); void *p = f(n); add(p); return p; }
void *realloc(void *o, size_t n) { static void *(*f)(void *, size_t); if (!f) f = dlsym(RTLD_NEXT, "realloc"); if (o) now -= malloc_usable_size(o); void *p = f(o, n); add(p); return p; }
void *calloc(size_t a, size_t b) { void *p = malloc(a * b); if (p) memset(p, 0, a * b); return p; }
void free(void *p) { static void (*f)(void *); if (!f) f = dlsym(RTLD_NEXT, "free"); if (p) now -= malloc_usable_size(p); f(p); }
__attribute__((destructor)) static void tell(void) { char *n = getenv("HEAP_OUT"); size_t m = most; FILE *f = n ? fopen(n, "w") : 0; if (f) { fprintf(f, "%zu\n", m); fclose(f); } }
