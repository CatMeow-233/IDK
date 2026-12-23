#ifndef DISPATCH_H
#define DISPATCH_H

#define DISPATCH_UNKNOWN (-1)

/* Run the named command on (a, b). Returns 0 or DISPATCH_UNKNOWN. */
int dispatch_run(const char *name, int a, int b, int *out);

#endif
