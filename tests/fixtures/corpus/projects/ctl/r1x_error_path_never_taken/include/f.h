#ifndef F_H
#define F_H
#include <stddef.h>
#define ARRAY_OK 0
#define ARRAY_ERR_OVERFLOW (-2)
#define ARRAY_ERR_NOMEM (-3)
/* Allocates n * size zeroed bytes into *out.  On an error *out is untouched. */
int array_new(size_t n, size_t size, unsigned char **out);
#endif
