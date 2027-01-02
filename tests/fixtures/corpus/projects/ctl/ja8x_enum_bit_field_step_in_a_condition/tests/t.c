#include "w.h"
int main(void) { struct job job = {WAITING, 0}; job_step(&job, 1, 1); return job.stage == DONE ? 0 : 1; }
