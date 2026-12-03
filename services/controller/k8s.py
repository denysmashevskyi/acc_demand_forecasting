"""Thin wrapper around the Kubernetes API: only the four calls the controller needs.

Inside a pod, `load_incluster_config()` uses the pod's ServiceAccount token. What that account
may do is limited by the Role in deploy/k8s/controller.yaml (get/patch Deployments in this namespace).
"""

from kubernetes import client, config


class Cluster:
    def __init__(self, namespace: str = "default"):
        try:
            config.load_incluster_config()  # running in a pod
        except config.ConfigException:
            config.load_kube_config()  # running on a laptop with ~/.kube/config
        self.apps = client.AppsV1Api()
        self.batch = client.BatchV1Api()
        self.namespace = namespace

    def replicas(self, name: str) -> int:
        return self.apps.read_namespaced_deployment(name, self.namespace).spec.replicas or 0

    def ready_replicas(self, name: str) -> int:
        return self.apps.read_namespaced_deployment(name, self.namespace).status.ready_replicas or 0

    def scale(self, name: str, n: int) -> None:
        # Same as: kubectl scale deployment <name> --replicas=<n>
        self.apps.patch_namespaced_deployment_scale(name, self.namespace, {"spec": {"replicas": n}})

    def set_cronjob_suspended(self, name: str, suspended: bool) -> None:
        # Same as: kubectl patch cronjob <name> -p '{"spec":{"suspend":true}}'
        self.batch.patch_namespaced_cron_job(name, self.namespace, {"spec": {"suspend": suspended}})
