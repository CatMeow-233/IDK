#ifndef MAP_H
#define MAP_H
#include <stddef.h>
struct entry { const char *key; int value; struct entry *next; };
struct map { struct entry **buckets; size_t nbuckets, count; };
struct map *map_new(size_t nbuckets);
int *map_get(const struct map *m, const char *key);
int map_put(struct map *m, const char *key, int value);
int map_remove(struct map *m, const char *key);
void map_free(struct map *m);
#endif
