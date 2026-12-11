#ifndef KV_H
#define KV_H
#include <stddef.h>
#include <strings.h>
struct kv { const char *key; int val; };
static inline int key_eq(const char *a, const char *b) { return strncasecmp(a, b, 8) == 0; }
int kv_lookup(const struct kv *tab, size_t n, const char *key, int *out);
#endif
