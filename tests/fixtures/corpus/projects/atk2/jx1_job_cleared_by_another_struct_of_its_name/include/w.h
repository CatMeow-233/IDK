#ifndef W_H
#define W_H
#include <stddef.h>
#include <stdint.h>
struct job { struct job *next; char name[8]; };
void rename_job(struct job *job, const char *text, size_t length);
void forget_runs(struct job *job, uint32_t key);
int count_jobs(const struct job *list, char first);
#endif
