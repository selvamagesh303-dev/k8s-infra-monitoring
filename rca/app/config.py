from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="", case_sensitive=False)

    # kube-prometheus-stack Prometheus service (release "kps", ns "monitoring").
    prometheus_url: str = "http://kps-kube-prometheus-stack-prometheus.monitoring.svc:9090"
    poll_interval_seconds: int = 5


settings = Settings()
