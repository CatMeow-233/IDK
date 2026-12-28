#ifndef W_H
#define W_H
#include <stddef.h>
struct w_job { struct w_job *next; int pages; char name[5]; };
void w_submit(struct w_job **jobs, struct w_job *job, const char *name, int pages);
int w_report(const struct w_job *jobs);
#endif
