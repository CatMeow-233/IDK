#ifndef W_H
#define W_H
enum stage { IDLE, WAITING, RUNNING, DONE };
struct job { enum stage stage : 3; unsigned tries : 5; };
void job_step(struct job *job, int is_ready, int is_last);
#endif
