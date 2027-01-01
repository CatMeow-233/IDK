#include "m.h"
#include <stdlib.h>
#include <string.h>

static unsigned hash(const char *s)
{
    unsigned h = 5381;
    while (*s)
        h = h * 33 + (unsigned char)*s++;
    return h;
}

struct map *map_new(size_t nbuckets)
{
    struct map *m = malloc(sizeof *m);
    if (!m)
        return NULL;
    m->buckets = calloc(nbuckets, sizeof *m->buckets);
    if (!m->buckets) {
        free(m);
        return NULL;
    }
    m->nbuckets = nbuckets;
    m->count = 0;
    return m;
}

int *map_get(const struct map *m, const char *key)
{
    for (struct entry *e = m->buckets[hash(key) % m->nbuckets]; e; e = e->next)
        if (strcmp(e->key, key) == 0)
            return &e->value;
    return NULL;
}

int map_put(struct map *m, const char *key, int value)
{
    int *old = map_get(m, key);
    if (old) {
        *old = value;
        return 0;
    }
    struct entry *e = malloc(sizeof *e);
    if (!e)
        return -1;
    struct entry **slot = &m->buckets[hash(key) % m->nbuckets];
    e->key = key;
    e->value = value;
    e->next = *slot;
    *slot = e;
    m->count++;
    return 1;
}

int map_remove(struct map *m, const char *key)
{
    for (struct entry **pp = &m->buckets[hash(key) % m->nbuckets]; *pp; pp = &(*pp)->next) {
        if (strcmp((*pp)->key, key) == 0) {
            struct entry *dead = *pp;
            *pp = dead->next;
            free(dead);
            m->count--;
            return 1;
        }
    }
    return 0;
}

void map_free(struct map *m)
{
    if (!m)
        return;
    for (size_t i = 0; i < m->nbuckets; i++) {
        struct entry *e = m->buckets[i], *next;
        for (; e; e = next) {
            next = e->next;
            free(e);
        }
    }
    free(m->buckets);
    free(m);
}
